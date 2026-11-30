import json
from uuid import uuid4

import httpx
import pytest

from events.clients.knowledge import (
    KbArticle,
    KnowledgeClient,
    KnowledgeUnavailable,
    get_knowledge_client,
)
from events.models import Event
from events.services.kb_response import is_easy, solution_section
from tests.fake_kb import (
    ARTICLE_CONTENT,
    ARTICLE_ID,
    ARTICLE_TITLE,
    AUTHOR_ID,
    SOLUTION_SECTION,
    FakeKnowledgeBase,
    published_article,
)

TOKEN = "jwt-del-usuario"


def _client(transport, base_url="http://kb.test"):
    return KnowledgeClient(base_url=base_url, timeout=2.0, transport=transport)


def _responding(response):
    return httpx.MockTransport(lambda request: response)


def _raising(error):
    def handler(request):
        raise error

    return httpx.MockTransport(handler)


def test_find_solution_sends_the_user_token_and_parses_the_first_article():
    kb = FakeKnowledgeBase()

    article = _client(kb.transport).find_solution(f"  {ARTICLE_TITLE}  ", token=TOKEN)

    assert article == KbArticle(
        ref=ARTICLE_ID, title=ARTICLE_TITLE, content=ARTICLE_CONTENT, author_ref=AUTHOR_ID
    )
    (request,) = kb.search_calls
    assert request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert request.url.params["q"] == ARTICLE_TITLE
    assert request.url.params["page_size"] == "1"


def test_find_solution_limits_the_query_to_the_kb_maximum():
    kb = FakeKnowledgeBase(articles=[])

    _client(kb.transport).find_solution("x" * 250, token=TOKEN)

    assert kb.search_calls[0].url.params["q"] == "x" * 200


def test_find_solution_without_matches_returns_none():
    assert (
        _client(FakeKnowledgeBase(articles=[]).transport).find_solution("vpn", token=TOKEN) is None
    )


def test_find_solution_ignores_articles_without_content():
    kb = FakeKnowledgeBase(articles=[published_article(contenido="   ")])

    assert _client(kb.transport).find_solution("vpn", token=TOKEN) is None


@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 429, 500, 503])
def test_find_solution_reports_http_errors(status_code):
    kb = FakeKnowledgeBase()
    kb.search_status = status_code

    with pytest.raises(KnowledgeUnavailable, match=f"HTTP {status_code}"):
        _client(kb.transport).find_solution("vpn", token=TOKEN)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (httpx.ReadTimeout("lento"), "Tiempo límite de 2 s agotado"),
        (httpx.ConnectTimeout("lento"), "Tiempo límite de 2 s agotado"),
        (httpx.ConnectError("caída"), r"Sin conexión con la KB \(ConnectError\)"),
    ],
)
def test_find_solution_reports_transport_errors(error, message):
    with pytest.raises(KnowledgeUnavailable, match=message):
        _client(_raising(error)).find_solution("vpn", token=TOKEN)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="no es json"),
        httpx.Response(200, json={"count": 0}),
        httpx.Response(200, json={"results": "no es lista"}),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"results": [{"titulo": "sin id"}]}),
        httpx.Response(200, json={"results": [published_article(id="no-es-uuid")]}),
        httpx.Response(200, json={"results": [published_article(titulo=7)]}),
        httpx.Response(200, json={"results": [published_article(autor_id=9)]}),
        httpx.Response(200, json={"results": ["no es objeto"]}),
    ],
)
def test_find_solution_rejects_malformed_responses(response):
    with pytest.raises(KnowledgeUnavailable, match="La KB respondió"):
        _client(_responding(response)).find_solution("vpn", token=TOKEN)


def test_missing_url_is_reported_without_network():
    with pytest.raises(KnowledgeUnavailable, match="Falta KNOWLEDGE_URL"):
        _client(_raising(AssertionError("no debe llamarse")), base_url="").find_solution(
            "vpn", token=TOKEN
        )


def test_register_usage_posts_only_the_interaction_id_and_is_idempotent():
    kb = FakeKnowledgeBase()
    client = _client(kb.transport)
    interaction = uuid4()

    client.register_usage(ARTICLE_ID, interaction_id=interaction, token=TOKEN)
    client.register_usage(ARTICLE_ID, interaction_id=interaction, token=TOKEN)

    first, second = kb.usage_calls
    assert first.url.path == f"/api/knowledge/v1/articulos/{ARTICLE_ID}/usos/"
    assert json.loads(first.content) == {"interaccion_id": str(interaction)}
    assert first.headers["Authorization"] == f"Bearer {TOKEN}"
    assert json.loads(second.content) == json.loads(first.content)
    assert len(kb.usages) == 1


@pytest.mark.parametrize("status_code", [401, 403, 404, 409, 503])
def test_register_usage_reports_rejections(status_code):
    kb = FakeKnowledgeBase()
    kb.usage_status = status_code

    with pytest.raises(KnowledgeUnavailable, match=f"HTTP {status_code}"):
        _client(kb.transport).register_usage(ARTICLE_ID, interaction_id=uuid4(), token=TOKEN)


def test_factory_respects_the_use_real_kb_switch(settings):
    settings.USE_REAL_KB = False
    assert get_knowledge_client() is None

    settings.USE_REAL_KB = True
    settings.KNOWLEDGE_URL = "http://knowledge:8006/"
    settings.KB_TIMEOUT_SECONDS = 2.0
    client = get_knowledge_client()
    assert client.base_url == "http://knowledge:8006"
    assert client.timeout == 2.0


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (ARTICLE_CONTENT, SOLUTION_SECTION),
        ("Intro\n\n### Solucion\nPaso único\n### Otra\nnada", "Paso único"),
        (
            "# Solution\nStep one\n## Detalle\nStep two\n# Notes\nx",
            "Step one\n## Detalle\nStep two",
        ),
        ("Sin encabezados.\nTodo es la solución.  ", "Sin encabezados.\nTodo es la solución."),
        ("## Solución\n\n## Notas\nVacía", "## Solución\n\n## Notas\nVacía"),
    ],
)
def test_solution_section(content, expected):
    assert solution_section(content) == expected


@pytest.mark.parametrize(
    ("priority", "easy"),
    [("", True), ("P4", True), ("P3", True), ("P2", False), ("P1", False)],
)
def test_easy_difficulty_follows_the_event_priority(settings, priority, easy):
    settings.KB_EASY_PRIORITIES = ["P3", "P4"]

    assert is_easy(Event(priority=priority)) is easy


def test_easy_priorities_are_configurable(settings):
    settings.KB_EASY_PRIORITIES = ["P2", "P3", "P4"]

    assert is_easy(Event(priority="P2")) is True
