"""Regla 2: auto-respuesta con la Base de Conocimiento y encuesta de satisfacción.

Aplica a eventos de usuario registrados con su JWT (la KB filtra los artículos por su
identidad) cuya dificultad es fácil: prioridad en KB_EASY_PRIORITIES o sin prioridad. El motor
de reglas decide antes y después de consultar la KB, así la regla 4 conserva su precedencia.
La consulta tiene tiempo límite (KB_TIMEOUT_SECONDS) y ocurre dentro de la transacción del
registro; si la KB falla, el evento continúa con la clasificación normal. El uso del artículo
se registra en la KB después del commit, con interaccion_id = id del evento (idempotente).

Mientras la encuesta espera respuesta el evento sigue en NEW y no se enruta. "Me sirvió" o el
vencimiento (KB_SURVEY_TIMEOUT_HOURS, lo aplica `retry_routing`) lo cierran con KB_RESOLVED;
"no me sirvió" lo devuelve a las reglas 4 a 9.
"""

import logging
import re
from dataclasses import replace
from datetime import timedelta
from functools import partial

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..clients.knowledge import KnowledgeUnavailable, get_knowledge_client
from ..models import (
    ActorType,
    ChangeType,
    ClosureCode,
    Destination,
    EventOrigin,
    EventState,
    KbAutoResponse,
    KbResponseStatus,
)
from ..rules import evaluate
from .dispatch import schedule_dispatch, to_rule_event
from .lifecycle import EventConflict, lock_event, record_history, transition_event

logger = logging.getLogger(__name__)

RULE_CODE = "R2"
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
SOLUTION_HEADING = re.compile(r"soluci[oó]n|solution", re.IGNORECASE)


class SurveyNotPending(EventConflict):
    code = "kb_survey_not_pending"


def is_easy(event) -> bool:
    return not event.priority or event.priority in settings.KB_EASY_PRIORITIES


def solution_section(content: str) -> str:
    """Devuelve la sección «Solución» del Markdown del artículo o, si no la tiene, todo."""
    lines = content.splitlines()
    for index, line in enumerate(lines):
        heading = HEADING.match(line)
        if not heading or not SOLUTION_HEADING.search(heading.group(2)):
            continue
        level = len(heading.group(1))
        body = []
        for following in lines[index + 1 :]:
            next_heading = HEADING.match(following)
            if next_heading and len(next_heading.group(1)) <= level:
                break
            body.append(following)
        section = "\n".join(body).strip()
        if section:
            return section
    return content.strip()


def _applies_rule_2(event, author_ref) -> bool:
    rule_event = replace(
        to_rule_event(event), kb_solution_author=author_ref, easy_difficulty=is_easy(event)
    )
    return evaluate(rule_event).rule == 2


def try_auto_response(event, *, user_token) -> bool:
    """Responde con la KB si aplica la regla 2. False = seguir con la clasificación normal."""
    if not user_token or event.state != EventState.NEW or event.origin != EventOrigin.USER:
        return False
    if not _applies_rule_2(event, author_ref="kb"):
        return False
    client = get_knowledge_client()
    if client is None:
        return False
    try:
        article = client.find_solution(event.title, token=user_token)
    except KnowledgeUnavailable as exc:
        logger.warning("kb_lookup_failed", extra={"event_id": str(event.pk), "error": str(exc)})
        record_history(
            event,
            change_type=ChangeType.SYSTEM,
            actor_type=ActorType.RULE,
            actor_ref=RULE_CODE,
            rule_code=RULE_CODE,
            description=f"Regla 2: la KB no respondió ({exc}); continúa la clasificación",
            metadata={"error": str(exc)},
        )
        return False
    if article is None or not _applies_rule_2(event, author_ref=article.author_ref):
        return False

    now = timezone.now()
    response = KbAutoResponse.objects.create(
        event=event,
        article_ref=article.ref,
        article_title=article.title[:200],
        author_ref=article.author_ref[:64],
        solution=solution_section(article.content),
        responded_at=now,
        survey_expires_at=now + timedelta(hours=settings.KB_SURVEY_TIMEOUT_HOURS),
    )
    record_history(
        event,
        change_type=ChangeType.ROUTING,
        actor_type=ActorType.RULE,
        actor_ref=RULE_CODE,
        rule_code=RULE_CODE,
        description=(
            f"Regla 2: auto-respuesta con el artículo «{response.article_title}» de la KB; "
            "encuesta enviada al usuario"
        ),
        metadata={
            "destination": Destination.SOLUTION_AUTHOR,
            "article_ref": response.article_ref,
            "author_ref": response.author_ref,
            "survey_expires_at": response.survey_expires_at.isoformat(),
        },
    )
    transaction.on_commit(partial(register_usage, response, user_token))
    return True


def register_usage(response, user_token) -> bool:
    """Registra en la KB el uso del artículo entregado. Nunca interrumpe el flujo."""
    if response.usage_registered:
        return True
    client = get_knowledge_client()
    if client is None or not user_token:
        return False
    try:
        client.register_usage(
            response.article_ref, interaction_id=response.event_id, token=user_token
        )
    except KnowledgeUnavailable as exc:
        logger.warning(
            "kb_usage_failed", extra={"event_id": str(response.event_id), "error": str(exc)}
        )
        response.usage_error = str(exc)[:200]
        response.save(update_fields=["usage_error"])
        return False
    response.usage_registered_at = timezone.now()
    response.usage_error = ""
    response.save(update_fields=["usage_registered_at", "usage_error"])
    return True


@transaction.atomic
def answer_survey(event, *, resolved: bool, actor_ref="", user_token=None):
    """«Me sirvió» cierra el evento; «no me sirvió» lo devuelve a la clasificación."""
    response = KbAutoResponse.objects.select_for_update().filter(event=event).first()
    if response is None or response.status != KbResponseStatus.AWAITING_FEEDBACK:
        raise SurveyNotPending("El evento no tiene una encuesta de la KB pendiente")
    event = lock_event(event)
    if event.state != EventState.NEW:
        raise SurveyNotPending(f"La encuesta ya no aplica: el evento está en {event.state}")

    response.status = KbResponseStatus.RESOLVED if resolved else KbResponseStatus.NOT_RESOLVED
    response.answered_at = timezone.now()
    response.save(update_fields=["status", "answered_at"])
    if resolved:
        event = transition_event(
            event,
            EventState.CLOSED,
            actor_type=ActorType.USER,
            actor_ref=actor_ref,
            closure_code=ClosureCode.KB_RESOLVED,
            rule_code=RULE_CODE,
            description="Encuesta de la regla 2: me sirvió",
        )
    else:
        record_history(
            event,
            change_type=ChangeType.NOTE,
            actor_type=ActorType.USER,
            actor_ref=actor_ref,
            rule_code=RULE_CODE,
            description="Encuesta de la regla 2: no me sirvió; continúa la clasificación",
            metadata={"article_ref": response.article_ref},
        )
        schedule_dispatch(event.pk)
    if not response.usage_registered:
        transaction.on_commit(partial(register_usage, response, user_token))
    return event


def expire_surveys(*, now=None, limit=100) -> int:
    """Cierra con KB_RESOLVED los eventos cuya encuesta venció sin respuesta."""
    now = now or timezone.now()
    ids = list(
        KbAutoResponse.objects.filter(
            status=KbResponseStatus.AWAITING_FEEDBACK, survey_expires_at__lte=now
        )
        .order_by("survey_expires_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )
    count = 0
    for pk in ids:
        with transaction.atomic():
            response = (
                KbAutoResponse.objects.select_for_update(skip_locked=True, of=("self",))
                .select_related("event")
                .filter(pk=pk, status=KbResponseStatus.AWAITING_FEEDBACK)
                .first()
            )
            if response is None:
                continue
            response.status = KbResponseStatus.EXPIRED
            response.save(update_fields=["status"])
            if response.event.state == EventState.NEW:
                transition_event(
                    response.event,
                    EventState.CLOSED,
                    actor_type=ActorType.RULE,
                    actor_ref=RULE_CODE,
                    closure_code=ClosureCode.KB_RESOLVED,
                    rule_code=RULE_CODE,
                    description=(
                        "Regla 2: la encuesta venció sin respuesta; "
                        "se cierra como resuelto por la KB"
                    ),
                )
            count += 1
    return count
