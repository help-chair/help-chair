"""Regla 2 con red real: un servidor TCP que nunca responde y la KB real del entorno local.

El servidor silencioso comprueba el tiempo límite de 2 s sin simular httpx. Las pruebas de
integración requieren INTEGRATION=1 y la KB levantada (`make up`); la del artículo publicado
requiere además KB_USER_JWT (token de un usuario final emitido por Accesos) y KB_QUERY (texto
que coincide con un artículo publicado y visible para ese usuario).
"""

import os
import socket
import time
from uuid import UUID, uuid4

import pytest
from rest_framework.test import APIClient

from events.clients.knowledge import KnowledgeClient
from events.models import EventHistory, EventRouting, KbAutoResponse

pytestmark = pytest.mark.django_db

KB_URL = os.environ.get("KNOWLEDGE_URL", "http://localhost:8006")


@pytest.fixture
def silent_kb():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(8)
    yield f"http://127.0.0.1:{server.getsockname()[1]}"
    server.close()


def _report(token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    body = {
        "origin": "USER",
        "event_type": "EXCEPTION",
        "category": "FAILURE",
        "title": "No puedo conectarme a la VPN",
        "message": "Desde esta mañana no entra la VPN.",
    }
    return client.post("/api/v1/events", body, format="json")


def _assert_continues_classification(event_id, reason):
    assert not KbAutoResponse.objects.filter(event_id=event_id).exists()
    assert EventRouting.objects.filter(event_id=event_id, rule_code="R6").exists()
    history = EventHistory.objects.get(event_id=event_id, rule_code="R2")
    assert reason in history.description


def test_a_kb_that_does_not_answer_is_abandoned_after_2_seconds(settings, silent_kb, user_token):
    settings.USE_REAL_KB = True
    settings.KNOWLEDGE_URL = silent_kb
    settings.KB_TIMEOUT_SECONDS = 2.0

    started = time.monotonic()
    response = _report(user_token)
    elapsed = time.monotonic() - started

    assert response.status_code == 201
    assert 1.8 <= elapsed < 3.5
    _assert_continues_classification(response.json()["id"], "Tiempo límite de 2 s agotado")


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("INTEGRATION"), reason="Usa INTEGRATION=1 y make up")
def test_real_kb_rejects_tokens_not_issued_by_access(settings, user_token):
    settings.USE_REAL_KB = True
    settings.KNOWLEDGE_URL = KB_URL
    settings.KB_TIMEOUT_SECONDS = 2.0

    response = _report(user_token)

    assert response.status_code == 201
    _assert_continues_classification(response.json()["id"], "HTTP 401")


@pytest.mark.integration
@pytest.mark.skipif(
    not (os.environ.get("INTEGRATION") and os.environ.get("KB_USER_JWT")),
    reason="Usa INTEGRATION=1, make up, KB_USER_JWT y KB_QUERY",
)
def test_real_kb_returns_a_published_solution_and_records_its_usage():
    token = os.environ["KB_USER_JWT"]
    client = KnowledgeClient(base_url=KB_URL, timeout=2.0)

    article = client.find_solution(os.environ.get("KB_QUERY", ""), token=token)

    assert article is not None, "KB_QUERY no coincide con un artículo publicado y visible"
    assert UUID(article.ref)
    assert article.title.strip() and article.content.strip()
    interaction = uuid4()
    client.register_usage(article.ref, interaction_id=interaction, token=token)
    client.register_usage(article.ref, interaction_id=interaction, token=token)
