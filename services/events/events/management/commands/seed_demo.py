"""Crea datos sintéticos repetibles para demos y UAT de Eventos."""

from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import override_settings

from events.clients.knowledge import KbArticle
from events.models import (
    ActorType,
    BusinessService,
    Event,
    EventCategory,
    EventHistory,
    EventNotification,
    EventOccurrence,
    EventOrigin,
    EventRouting,
    EventSource,
    EventState,
    EventType,
    Impact,
    KbAutoResponse,
    OutboxMessage,
    RecurrenceAction,
    RecurrencePolicy,
    ServiceImportance,
    SlaPolicy,
    SourceKind,
    Urgency,
)
from events.priority_defaults import DEFAULT_SLA_MINUTES
from events.services.lifecycle import assign_event, transition_event
from events.services.registration import register_event

DEMO_MARKER = "Help Chair Events demo seed v1"
DEMO_INGESTION_PREFIX = "demo-events-v1-"
DEMO_ACTOR = "demo-seed"
THRESHOLD_COUNT = 3
WINDOW_DAYS = 7

SERVICES = (
    {
        "code": "demo-platform-core",
        "name": "Demo - Plataforma central",
        "description": DEMO_MARKER,
        "importance": ServiceImportance.CRITICAL,
        "owner_department_ref": "demo-platform",
        "is_active": True,
    },
    {
        "code": "demo-collaboration",
        "name": "Demo - Colaboración",
        "description": DEMO_MARKER,
        "importance": ServiceImportance.MEDIUM,
        "owner_department_ref": "demo-workplace",
        "is_active": True,
    },
)

SOURCES = (
    ("Demo Events Seed - Platform", SourceKind.WEBHOOK),
    ("Demo Events Seed - User", SourceKind.USER_FORM),
)


class DemoKnowledgeClient:
    """KB local sintética para que R2 no dependa de otro servicio ni haga llamadas de red."""

    def find_solution(self, query, *, token):
        if not query or not token:
            return None
        return KbArticle(
            ref="00000000-0000-4000-8000-000000000209",
            title="Demo: recuperar acceso a la VPN",
            content="# Solución\nReinicia el cliente VPN e inicia sesión de nuevo.",
            author_ref="demo-kb-author",
        )

    def register_usage(self, article_ref, *, interaction_id, token):
        return None


class Command(BaseCommand):
    help = "Crea servicios, SLA y eventos sintéticos para demos y UAT."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Recrea los eventos demo y restaura solo la configuración reservada al demo.",
        )

    def handle(self, *args, reset=False, **options):
        try:
            with patch(
                "events.services.kb_response.get_knowledge_client",
                return_value=DemoKnowledgeClient(),
            ):
                with override_settings(ROUTING_DISPATCH_MODE="deferred"):
                    with transaction.atomic():
                        self.seed(reset=reset)
        except CommandError:
            raise
        self.stdout.write(self.style.SUCCESS("Seed demo de Eventos completado."))

    def seed(self, *, reset):
        call_command("seed_defaults", stdout=self.stdout, stderr=self.stderr)

        services = {}
        service_counts = {"creados": 0, "reutilizados": 0}
        for values in SERVICES:
            service, created = BusinessService.objects.get_or_create(
                code=values["code"],
                defaults={**values, "created_by_ref": DEMO_ACTOR},
            )
            if service.description != DEMO_MARKER or service.created_by_ref != DEMO_ACTOR:
                raise CommandError(
                    f"Seed cancelado: el código de servicio reservado {service.code!r} "
                    "ya pertenece a otro registro."
                )
            if reset:
                for field, value in values.items():
                    setattr(service, field, value)
                service.updated_by_ref = DEMO_ACTOR
                service.save()
            service_counts["creados" if created else "reutilizados"] += 1
            services[service.code] = service

        core_service = services["demo-platform-core"]
        service_sla_counts = self.seed_service_slas(services.values(), reset=reset)
        recurrence_counts = self.seed_recurrence(core_service, reset=reset)
        source_counts = self.seed_sources(reset=reset)

        if reset:
            self.clear_demo_events()

        event_counts = {"creados": 0, "reutilizados": 0}
        occurrence_counts = {"creadas": 0, "reutilizadas": 0}
        registrations = (
            self.event_data(
                "r1-informational",
                core_service,
                "R1: heartbeat",
                action_required=False,
            ),
            self.event_data(
                "r2-kb-solution",
                services["demo-collaboration"],
                "VPN no conecta",
                origin=EventOrigin.USER,
                event_type=EventType.EXCEPTION,
                impact=Impact.MEDIUM,
                urgency=Urgency.MEDIUM,
            ),
            *(
                self.event_data(
                    "r7-recurrence",
                    core_service,
                    "R3/R7: uso de disco elevado",
                    ingestion_suffix=str(number),
                    event_type=EventType.WARNING,
                    message="Uso de disco del volumen de demo por encima del nivel habitual.",
                    impact=Impact.HIGH,
                    urgency=Urgency.HIGH,
                    category=EventCategory.GENERAL,
                )
                for number in range(1, THRESHOLD_COUNT + 1)
            ),
            self.event_data(
                "r4-security",
                core_service,
                "R4: intento de acceso sospechoso",
                event_type=EventType.EXCEPTION,
                category=EventCategory.SECURITY,
            ),
            self.event_data(
                "r5-catalog-request",
                services["demo-collaboration"],
                "R5: acceso al espacio de colaboración",
                origin=EventOrigin.USER,
                event_type=EventType.INFORMATION,
                category=EventCategory.REQUEST,
            ),
            self.event_data(
                "r6-failure",
                core_service,
                "R6: servicio de búsqueda no disponible",
                event_type=EventType.EXCEPTION,
                category=EventCategory.FAILURE,
                impact=Impact.HIGH,
                urgency=Urgency.HIGH,
            ),
            self.event_data(
                "r8-change",
                core_service,
                "R8: ampliar capacidad de almacenamiento",
                origin=EventOrigin.USER,
                event_type=EventType.INFORMATION,
                category=EventCategory.CHANGE,
            ),
            self.event_data(
                "r9-lifecycle",
                core_service,
                "R9: revisión manual del agente",
                event_type=EventType.INFORMATION,
                action_required=True,
                impact=Impact.HIGH,
                urgency=Urgency.HIGH,
            ),
        )

        lifecycle_event = None
        for data in registrations:
            key = data["ingestion_key"]
            occurrence_exists = EventOccurrence.objects.filter(ingestion_key=key).exists()
            event, created = register_event(
                data,
                actor_ref=DEMO_ACTOR,
                reporter_ref="demo-reporter",
                kb_token="demo-seed-token" if key.endswith("r2-kb-solution-1") else None,
            )
            event_counts["creados" if created else "reutilizados"] += int(created)
            event_counts["reutilizados"] += int(not created)
            occurrence_counts["reutilizadas" if occurrence_exists else "creadas"] += 1
            if key.endswith("r9-lifecycle-1"):
                lifecycle_event = event
                if created:
                    lifecycle_event = self.apply_lifecycle(lifecycle_event)

        self.stdout.write(
            "Servicios demo: "
            f"{service_counts['creados']} creados, "
            f"{service_counts['reutilizados']} reutilizados."
        )
        self.stdout.write(
            "SLA de servicio: "
            f"{service_sla_counts['creados']} creados, "
            f"{service_sla_counts['reutilizados']} reutilizados."
        )
        self.stdout.write(
            "Política de recurrencia demo: "
            f"{recurrence_counts['creados']} creada, "
            f"{recurrence_counts['reutilizados']} reutilizada."
        )
        self.stdout.write(
            "Fuentes demo: "
            f"{source_counts['creadas']} creadas, "
            f"{source_counts['reutilizadas']} reutilizadas."
        )
        self.stdout.write(
            "Registros de evento: "
            f"{event_counts['creados']} creados, "
            f"{event_counts['reutilizados']} reutilizados; "
            f"ocurrencias: {occurrence_counts['creadas']} creadas, "
            f"{occurrence_counts['reutilizadas']} reutilizadas."
        )
        if lifecycle_event:
            self.stdout.write(
                f"Evento de ciclo de vida demo: {lifecycle_event.pk} [{lifecycle_event.state}]."
            )

    @staticmethod
    def event_data(
        scenario,
        service,
        title,
        *,
        origin=EventOrigin.SYSTEM,
        event_type=EventType.INFORMATION,
        category=EventCategory.GENERAL,
        action_required=True,
        message="Evento sintético del entorno de demostración.",
        impact=Impact.MEDIUM,
        urgency=Urgency.MEDIUM,
        ingestion_suffix="1",
    ):
        return {
            "origin": origin,
            "event_type": event_type,
            "category": category,
            "title": title,
            "message": message,
            "service": service,
            "source": EventSource.objects.get(
                name=(
                    "Demo Events Seed - User"
                    if origin == EventOrigin.USER
                    else "Demo Events Seed - Platform"
                )
            ),
            "impact": impact,
            "urgency": urgency,
            "action_required": action_required,
            "payload": {"demo_marker": DEMO_MARKER, "scenario": scenario},
            "ingestion_key": f"{DEMO_INGESTION_PREFIX}{scenario}-{ingestion_suffix}",
        }

    def seed_service_slas(self, services, *, reset):
        counts = {"creados": 0, "reutilizados": 0}
        for service in services:
            for priority, (response, resolution) in DEFAULT_SLA_MINUTES.items():
                values = {
                    "response_minutes": response,
                    "resolution_minutes": resolution,
                    "uses_business_hours": False,
                }
                policy, created = SlaPolicy.objects.get_or_create(
                    service=service,
                    priority=priority,
                    defaults={**values, "created_by_ref": DEMO_ACTOR},
                )
                if reset and not created and policy.created_by_ref != DEMO_ACTOR:
                    raise CommandError(
                        f"Seed cancelado: el SLA {priority} de {service.code!r} "
                        "no pertenece a los datos demo."
                    )
                if reset:
                    for field, value in values.items():
                        setattr(policy, field, value)
                    policy.updated_by_ref = DEMO_ACTOR
                    policy.save()
                counts["creados" if created else "reutilizados"] += 1
        return counts

    @staticmethod
    def seed_recurrence(service, *, reset):
        values = {
            "threshold_count": THRESHOLD_COUNT,
            "window_days": WINDOW_DAYS,
            "action": RecurrenceAction.CREATE_PROBLEM,
            "is_active": True,
        }
        policy, created = RecurrencePolicy.objects.get_or_create(
            event_type=EventType.WARNING,
            category=EventCategory.GENERAL,
            service=service,
            defaults={**values, "created_by_ref": DEMO_ACTOR},
        )
        if reset and not created and policy.created_by_ref != DEMO_ACTOR:
            raise CommandError("Seed cancelado: la política de recurrencia no pertenece al demo.")
        if reset:
            for field, value in values.items():
                setattr(policy, field, value)
            policy.updated_by_ref = DEMO_ACTOR
            policy.save()
        return {"creados": int(created), "reutilizados": int(not created)}

    def seed_sources(self, *, reset):
        counts = {"creadas": 0, "reutilizadas": 0}
        for name, kind in SOURCES:
            source, created = EventSource.objects.get_or_create(
                name=name,
                defaults={
                    "kind": kind,
                    "is_active": True,
                    "created_by_ref": DEMO_ACTOR,
                },
            )
            if not created and source.created_by_ref != DEMO_ACTOR:
                raise CommandError(
                    f"Seed cancelado: la fuente reservada {name!r} ya pertenece a otro registro."
                )
            if reset:
                source.kind = kind
                source.is_active = True
                source.updated_by_ref = DEMO_ACTOR
                source.save(update_fields=["kind", "is_active", "updated_by_ref", "updated_at"])
            counts["creadas" if created else "reutilizadas"] += 1
        return counts

    @staticmethod
    def clear_demo_events():
        event_ids = list(
            Event.objects.filter(occurrences__ingestion_key__startswith=DEMO_INGESTION_PREFIX)
            .distinct()
            .values_list("pk", flat=True)
        )
        if not event_ids:
            return
        if (
            EventOccurrence.objects.filter(event_id__in=event_ids)
            .exclude(ingestion_key__startswith=DEMO_INGESTION_PREFIX)
            .exists()
        ):
            raise CommandError(
                "Seed cancelado: un evento demo contiene ocurrencias ajenas; "
                "no se eliminaron datos."
            )
        EventNotification.objects.filter(event_id__in=event_ids).delete()
        KbAutoResponse.objects.filter(event_id__in=event_ids).delete()
        EventRouting.objects.filter(event_id__in=event_ids).delete()
        EventHistory.objects.filter(event_id__in=event_ids).delete()
        EventOccurrence.objects.filter(event_id__in=event_ids).delete()
        OutboxMessage.objects.filter(aggregate_id__in=event_ids).delete()
        Event.objects.filter(pk__in=event_ids).delete()

    @staticmethod
    def apply_lifecycle(event):
        event = assign_event(
            event,
            assigned_to_ref="demo-agent",
            actor_type=ActorType.USER,
            actor_ref=DEMO_ACTOR,
        )
        for state in (
            EventState.IN_PROGRESS,
            EventState.ON_HOLD,
            EventState.IN_PROGRESS,
            EventState.RESOLVED,
            EventState.CLOSED,
            EventState.REOPENED,
        ):
            event = transition_event(
                event,
                state,
                actor_type=ActorType.USER,
                actor_ref=DEMO_ACTOR,
            )
        return event
