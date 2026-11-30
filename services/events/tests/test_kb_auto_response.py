"""Regla 2 por la API de Eventos contra la KB simulada (tests/fake_kb.py)."""

import json
from datetime import timedelta

import httpx
import pytest
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from events.models import (
    ChangeType,
    ClosureCode,
    Event,
    EventHistory,
    EventRouting,
    EventState,
    KbAutoResponse,
    KbResponseStatus,
    OutboxMessage,
    PriorityMatrix,
)
from events.services.kb_response import expire_surveys
from tests.factories import make_event
from tests.fake_kb import ARTICLE_ID, ARTICLE_TITLE, AUTHOR_ID, SOLUTION_SECTION

pytestmark = pytest.mark.django_db

REPORTER = "end-user-1"


def _client(token=None):
    client = APIClient()
    if token is not None:
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def _report(token=None, **overrides):
    body = {
        "origin": "USER",
        "event_type": "EXCEPTION",
        "category": "FAILURE",
        "title": ARTICLE_TITLE,
        "message": "Desde esta mañana no entra la VPN.",
    }
    body.update(overrides)
    return _client(token).post("/api/v1/events", body, format="json")


def _answer(event_id, token, resolved=True):
    return _client(token).post(
        f"/api/v1/events/{event_id}/kb-survey", {"resolved": resolved}, format="json"
    )


@pytest.fixture
def answered_by_kb(fake_kb, user_token, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = _report(user_token)
    assert response.status_code == 201
    return Event.objects.get(pk=response.json()["id"])


def _assert_continues_classification(event_id):
    event = Event.objects.get(pk=event_id)
    assert event.state == EventState.NEW
    assert not KbAutoResponse.objects.filter(event=event).exists()
    routing = EventRouting.objects.get(event=event)
    assert (routing.destination, routing.rule_code) == ("INCIDENTS", "R6")


@pytest.mark.django_db(transaction=True)
def test_rule_2_answers_with_the_solution_and_the_survey(fake_kb, user_token):
    response = _report(user_token)

    assert response.status_code == 201
    body = response.json()
    kb = body["kb_response"]
    assert kb["status"] == KbResponseStatus.AWAITING_FEEDBACK
    assert kb["solution"] == {
        "article_ref": ARTICLE_ID,
        "title": ARTICLE_TITLE,
        "content": SOLUTION_SECTION,
        "author_ref": AUTHOR_ID,
    }
    assert kb["survey"]["question"] == "¿Te sirvió esta solución?"
    assert kb["survey"]["answered_at"] is None
    assert kb["survey"]["resolved"] is None
    assert kb["usage_registered"] is True

    event = Event.objects.get(pk=body["id"])
    assert event.state == EventState.NEW
    assert event.reporter_ref == REPORTER
    assert not EventRouting.objects.filter(event=event).exists()
    response_row = event.kb_response
    assert response_row.survey_expires_at - response_row.responded_at == timedelta(hours=48)
    history = EventHistory.objects.get(event=event, rule_code="R2")
    assert history.change_type == ChangeType.ROUTING
    assert history.metadata["destination"] == "SOLUTION_AUTHOR"
    assert history.metadata["author_ref"] == AUTHOR_ID

    (search,) = fake_kb.search_calls
    assert search.headers["Authorization"] == f"Bearer {user_token}"
    assert search.url.params["q"] == ARTICLE_TITLE
    (usage,) = fake_kb.usage_calls
    assert usage.url.path == f"/api/knowledge/v1/articulos/{ARTICLE_ID}/usos/"
    assert json.loads(usage.content) == {"interaccion_id": str(event.pk)}
    assert usage.headers["Authorization"] == f"Bearer {user_token}"


def test_the_solution_stays_visible_in_the_event_detail(answered_by_kb):
    body = _client().get(f"/api/v1/events/{answered_by_kb.pk}").json()

    assert body["kb_response"]["solution"]["content"] == SOLUTION_SECTION


def test_events_without_kb_response_omit_the_block(fake_kb):
    response = _report()

    assert response.status_code == 201
    assert "kb_response" not in response.json()
    assert "kb_response" not in _client().get(f"/api/v1/events/{response.json()['id']}").json()


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (httpx.ReadTimeout("lento"), "Tiempo límite de 2 s agotado"),
        (httpx.ConnectError("caída"), "Sin conexión con la KB"),
    ],
)
def test_kb_transport_failure_continues_the_classification(fake_kb, user_token, error, reason):
    fake_kb.search_error = error

    response = _report(user_token)

    assert response.status_code == 201
    assert "kb_response" not in response.json()
    _assert_continues_classification(response.json()["id"])
    history = EventHistory.objects.get(event_id=response.json()["id"], rule_code="R2")
    assert reason in history.description
    assert "continúa la clasificación" in history.description


@pytest.mark.parametrize("status_code", [401, 403, 500, 503])
def test_kb_http_errors_continue_the_classification(fake_kb, user_token, status_code):
    fake_kb.search_status = status_code

    response = _report(user_token)

    _assert_continues_classification(response.json()["id"])
    assert f"HTTP {status_code}" in EventHistory.objects.get(rule_code="R2").description


def test_without_a_kb_solution_the_classification_continues(fake_kb, user_token):
    fake_kb.articles = []

    response = _report(user_token)

    _assert_continues_classification(response.json()["id"])
    assert not EventHistory.objects.filter(rule_code="R2").exists()


@pytest.mark.parametrize(
    ("matrix_priority", "applies"),
    [("P4", True), ("P3", True), ("P2", False), ("P1", False)],
)
def test_only_easy_priorities_are_answered_by_the_kb(fake_kb, user_token, matrix_priority, applies):
    PriorityMatrix.objects.create(impact="HIGH", urgency="HIGH", priority=matrix_priority)

    response = _report(user_token, impact="HIGH", urgency="HIGH")

    assert response.json()["priority"] == matrix_priority
    assert ("kb_response" in response.json()) is applies
    assert bool(fake_kb.search_calls) is applies
    assert EventRouting.objects.filter(event_id=response.json()["id"]).exists() is not applies


@pytest.mark.parametrize(
    "token_kind",
    ["anonymous", "agent"],
)
def test_the_kb_is_only_queried_with_the_reporter_token(fake_kb, jwt_tokens, token_kind):
    token = None if token_kind == "anonymous" else jwt_tokens(permissions=("tickets:atender",))

    response = _report(token)

    assert response.status_code == 201
    assert not fake_kb.requests
    _assert_continues_classification(response.json()["id"])


def test_the_switch_off_keeps_events_isolated_from_the_kb(fake_kb, settings, user_token):
    settings.USE_REAL_KB = False

    response = _report(user_token)

    assert not fake_kb.requests
    _assert_continues_classification(response.json()["id"])


def test_security_events_keep_rule_4_precedence(fake_kb, user_token):
    response = _report(user_token, category="SECURITY")

    assert response.status_code == 201
    assert not fake_kb.requests
    assert OutboxMessage.objects.filter(
        aggregate_id=response.json()["id"], subject="events.routed.access"
    ).exists()


def test_system_events_never_query_the_kb(fake_kb, user_token):
    _report(user_token, origin="SYSTEM")

    assert not fake_kb.requests


def test_duplicates_are_not_routed_while_the_survey_is_pending(answered_by_kb, user_token, fake_kb):
    response = _report(user_token)

    assert response.status_code == 200
    assert response.json()["id"] == str(answered_by_kb.pk)
    assert response.json()["occurrence_count"] == 2
    assert not EventRouting.objects.filter(event=answered_by_kb).exists()
    assert len(fake_kb.search_calls) == 1


def test_it_helped_closes_the_event_as_resolved_by_the_kb(answered_by_kb, user_token):
    response = _answer(answered_by_kb.pk, user_token, resolved=True)

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == EventState.CLOSED
    assert body["closure_code"] == ClosureCode.KB_RESOLVED
    assert body["kb_response"]["status"] == KbResponseStatus.RESOLVED
    assert body["kb_response"]["survey"]["resolved"] is True
    assert body["kb_response"]["survey"]["answered_at"] is not None
    assert not EventRouting.objects.filter(event=answered_by_kb).exists()
    closing = EventHistory.objects.get(event=answered_by_kb, change_type=ChangeType.STATE_CHANGE)
    assert (closing.to_state, closing.rule_code, closing.actor_ref) == ("CLOSED", "R2", REPORTER)
    assert OutboxMessage.objects.filter(
        aggregate_id=answered_by_kb.pk, subject="events.state_changed"
    ).exists()


def test_it_did_not_help_returns_the_event_to_the_classification(answered_by_kb, user_token):
    response = _answer(answered_by_kb.pk, user_token, resolved=False)

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == EventState.NEW
    assert body["kb_response"]["status"] == KbResponseStatus.NOT_RESOLVED
    assert body["kb_response"]["survey"]["resolved"] is False
    routing = EventRouting.objects.get(event=answered_by_kb)
    assert (routing.destination, routing.rule_code) == ("INCIDENTS", "R6")
    note = EventHistory.objects.get(event=answered_by_kb, change_type=ChangeType.NOTE)
    assert note.description == "Encuesta de la regla 2: no me sirvió; continúa la clasificación"


def test_only_the_reporter_answers_the_survey(answered_by_kb, jwt_tokens):
    assert _answer(answered_by_kb.pk, None).status_code == 401
    assert _answer(answered_by_kb.pk, "no-es-un-jwt").status_code == 401

    other_user = jwt_tokens(subject="otro-usuario", role="usuario_final", permissions=())
    agent = jwt_tokens(subject="agente-1", permissions=("tickets:atender",))
    for token in (other_user, agent):
        response = _answer(answered_by_kb.pk, token)
        assert response.status_code == 403
        assert response.json()["code"] == "permission_denied"

    answered_by_kb.refresh_from_db()
    assert answered_by_kb.kb_response.status == KbResponseStatus.AWAITING_FEEDBACK


def test_the_survey_is_answered_only_once(answered_by_kb, user_token):
    assert _answer(answered_by_kb.pk, user_token, resolved=False).status_code == 200

    response = _answer(answered_by_kb.pk, user_token, resolved=True)

    assert response.status_code == 409
    assert response.json()["code"] == "kb_survey_not_pending"


def test_events_without_survey_reject_answers(user_token):
    event = make_event(origin="USER", reporter_ref=REPORTER)

    response = _answer(event.pk, user_token)

    assert response.status_code == 409
    assert response.json()["code"] == "kb_survey_not_pending"


def test_survey_answer_validation_and_unknown_events(answered_by_kb, user_token):
    response = _client(user_token).post(
        f"/api/v1/events/{answered_by_kb.pk}/kb-survey", {}, format="json"
    )
    assert response.status_code == 422
    assert "resolved" in response.json()["fields"]

    unknown = "00000000-0000-4000-8000-000000000999"
    assert _answer(unknown, user_token).status_code == 404


def test_a_failed_usage_is_retried_when_the_user_answers(
    fake_kb, user_token, django_capture_on_commit_callbacks
):
    fake_kb.usage_status = 503
    with django_capture_on_commit_callbacks(execute=True):
        body = _report(user_token).json()

    stored = KbAutoResponse.objects.get(event_id=body["id"])
    assert stored.usage_registered is False
    assert stored.usage_error == "La KB respondió HTTP 503"

    fake_kb.usage_status = None
    with django_capture_on_commit_callbacks(execute=True):
        _answer(body["id"], user_token, resolved=True)

    stored.refresh_from_db()
    assert stored.usage_registered is True
    assert stored.usage_error == ""
    assert len(fake_kb.usage_calls) == 2


def test_usage_is_not_sent_twice_once_registered(
    answered_by_kb, user_token, fake_kb, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        _answer(answered_by_kb.pk, user_token, resolved=True)

    assert len(fake_kb.usage_calls) == 1


def _expire(event):
    KbAutoResponse.objects.filter(event=event).update(
        survey_expires_at=timezone.now() - timedelta(minutes=1)
    )


def test_unanswered_surveys_close_the_event_when_they_expire(answered_by_kb):
    assert expire_surveys() == 0
    _expire(answered_by_kb)

    assert expire_surveys() == 1

    answered_by_kb.refresh_from_db()
    assert answered_by_kb.state == EventState.CLOSED
    assert answered_by_kb.closure_code == ClosureCode.KB_RESOLVED
    assert answered_by_kb.kb_response.status == KbResponseStatus.EXPIRED
    closing = EventHistory.objects.get(event=answered_by_kb, change_type=ChangeType.STATE_CHANGE)
    assert (closing.actor_type, closing.rule_code) == ("RULE", "R2")
    assert expire_surveys() == 0


def test_expiry_does_not_close_events_already_taken_by_an_agent(answered_by_kb):
    Event.objects.filter(pk=answered_by_kb.pk).update(
        state=EventState.ASSIGNED, assigned_to_ref="agente-1"
    )
    _expire(answered_by_kb)

    assert expire_surveys() == 1

    answered_by_kb.refresh_from_db()
    assert answered_by_kb.state == EventState.ASSIGNED
    assert answered_by_kb.kb_response.status == KbResponseStatus.EXPIRED


def test_answers_are_rejected_after_an_agent_takes_the_event(answered_by_kb, user_token):
    Event.objects.filter(pk=answered_by_kb.pk).update(
        state=EventState.ASSIGNED, assigned_to_ref="agente-1"
    )

    response = _answer(answered_by_kb.pk, user_token)

    assert response.status_code == 409
    assert response.json()["code"] == "kb_survey_not_pending"


def test_the_routing_worker_also_expires_surveys(answered_by_kb, capsys):
    _expire(answered_by_kb)

    call_command("retry_routing")

    output = capsys.readouterr().out
    assert "Reintentadas: 0" in output
    assert "Encuestas vencidas: 1" in output
