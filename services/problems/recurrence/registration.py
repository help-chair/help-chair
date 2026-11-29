"""Registro local #41: recalcula la proyección y escribe bajo el mismo lock/atomic."""

from django.db import transaction
from django.utils import timezone

from problems.models import Problem, ProblemIncident
from recurrence.detection import detect
from recurrence.models import (
    EpisodeIncident,
    IncidentObservation,
    ProblemEpisode,
    RegisteredPattern,
)
from recurrence.observations import company_lock
from recurrence.validation import ObservationError, aware_utc


def register(*, company_ref, threshold, window_days, as_of, policy):
    """No recibe candidatos externos ni adopta problemas manuales.

    Contexto de empresa y corte proceden del operador confiable. Retornar dentro
    de otro atomic no acredita el commit externo ni autoriza un ACK de transporte.
    """
    if type(threshold) is not int or not 1 <= threshold <= 2**31 - 1:
        raise ObservationError("positive-threshold-required")
    if type(window_days) is not int or not 1 <= window_days <= 2**31 - 1:
        raise ObservationError("positive-window-days-required")
    result = {"created": 0, "linked": 0, "closed": 0}
    with transaction.atomic():
        # detect valida empresa/política/tiempo antes de consultar y toma el lock
        # de ingesta. El atomic externo conserva ese lock hasta todo el registro.
        snapshot = detect(
            company_ref=company_ref,
            threshold=1,
            window_days=window_days,
            as_of=as_of,
            policy=policy,
        )
        company_lock(company_ref)
        if as_of > aware_utc(timezone.now()):
            raise ObservationError("future-registration-time")
        groups = {group["service"]: group for group in snapshot["candidates"]}
        patterns = {
            item.affected_service: item
            for item in RegisteredPattern.objects.filter(company_ref=company_ref, policy=policy)
        }
        for service in sorted(groups.keys() | patterns.keys()):
            pattern = patterns.get(service)
            if pattern is None:
                if groups[service]["count"] < threshold:
                    continue
                pattern = RegisteredPattern.objects.create(
                    company_ref=company_ref,
                    policy=policy,
                    affected_service=service,
                    evaluated_through=as_of,
                    observed_through=timezone.now(),
                )
            if as_of < pattern.evaluated_through:
                raise ObservationError("registration-time-regression")
            # Bloqueo de fila también frente a cambios de estado normales del
            # Problem. Sin actualizar jamás su estado, título o responsable.
            episodes = list(ProblemEpisode.objects.filter(pattern=pattern).order_by("number"))
            problems = {
                item.pk: item
                for item in Problem.objects.select_for_update()
                .filter(pk__in=[episode.problem_id for episode in episodes])
                .order_by("pk")
            }
            # Reloj del proceso DESPUÉS de bloquear el estado real, separado del
            # corte histórico del detector. No atribuir al cierre una fecha que
            # Problem no registra, ni aceptar retroceso del reloj del operador.
            observed_at = aware_utc(timezone.now())
            if observed_at < pattern.observed_through or as_of > observed_at:
                raise ObservationError("registration-clock-regression")
            active = None
            for episode in episodes:
                problem = problems[episode.problem_id]
                if episode.closed_at is not None:
                    if problem.status != Problem.Status.CLOSED:
                        raise ObservationError("closed-episode-reopened")
                else:
                    active = episode
            if active and problems[active.problem_id].status == Problem.Status.CLOSED:
                active.closed_at = observed_at
                active.save(update_fields=["closed_at"])
                pattern.closed_through = observed_at
                result["closed"] += 1
                # No inferir fecha de cierre a partir de updated_at ni admitir
                # los incidentes de esta evaluación como un episodio nuevo.
                rows = []
                active = None
            else:
                refs = groups.get(service, {}).get("incident_refs", [])
                rows = IncidentObservation.objects.filter(
                    company_ref=company_ref,
                    affected_service=service,
                    incident_ref__in=refs,
                ).order_by("occurred_at", "incident_ref")
                if pattern.closed_through is not None:
                    rows = rows.filter(occurred_at__gt=pattern.closed_through)
                memberships = EpisodeIncident.objects.filter(observation__in=rows).select_related(
                    "episode", "link", "observation"
                )
                for member in memberships:
                    if (
                        member.episode.pattern_id != pattern.pk
                        or member.link.problem_id != member.episode.problem_id
                        or member.link.incident_id != member.observation.incident_ref
                    ):
                        raise ObservationError("registration-evidence-conflict")
                rows = list(rows.exclude(episodeincident__isnull=False))
            if active is None and len(rows) >= threshold:
                # Plantilla de dominio explícita: candidato, no causa probada.
                # Prioridad media/estado registrado son los defaults del modelo
                # existente; sin inventar usuario ni atribuir autoría automática.
                problem = Problem.objects.create(
                    title="Candidato de recurrencia por servicio",
                    description=(
                        "Agrupación por igualdad exacta de servicio; requiere revisión "
                        "de soporte y no demuestra una causa común."
                    ),
                    origin=Problem.Origin.PATTERN,
                )
                active = ProblemEpisode.objects.create(
                    pattern=pattern,
                    number=(episodes[-1].number + 1 if episodes else 1),
                    problem=problem,
                    opened_at=as_of,
                    opening_threshold=threshold,
                    opening_window_days=window_days,
                )
                result["created"] += 1
            if active is not None:
                for observation in rows:
                    link, created = ProblemIncident.objects.get_or_create(
                        problem_id=active.problem_id,
                        incident_id=observation.incident_ref,
                    )
                    if EpisodeIncident.objects.filter(link=link).exists():
                        raise ObservationError("episode-link-conflict")
                    EpisodeIncident.objects.create(
                        episode=active, observation=observation, link=link
                    )
                    result["linked"] += int(created)
            pattern.evaluated_through = as_of
            pattern.observed_through = observed_at
            pattern.save(update_fields=["evaluated_through", "observed_through", "closed_through"])
    return result
