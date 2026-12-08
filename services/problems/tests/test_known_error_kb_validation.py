"""#265 parte B: alta y PATCH de errores conocidos validan articulo_kb_id contra Knowledge.

Knowledge se simula: ``knowledge`` sustituye la consulta en las vistas y ``fake_kb`` levanta el
servidor HTTP en loopback de test_knowledge_client.py. Ninguna prueba usa una KB real.
"""

import threading

import pytest
from django.db import connection

from core.knowledge import ArticleCheck, ArticleStatus
from problems.models import KnownError, Problem
from tests.factories import KnownErrorFactory, ProblemFactory
from tests.test_knowledge_client import ARTICLE as KB_ARTICLE
from tests.test_knowledge_client import PATH as KB_PATH
from tests.test_knowledge_client import FakeKnowledge, article

pytestmark = pytest.mark.django_db

URL = "/api/problems/v1/errores-conocidos/"
ARTICLE = "10900000-0000-4000-8000-000000000002"
REJECTIONS = [
    (ArticleStatus.DRAFT, "El artículo de KB no está publicado."),
    (ArticleStatus.ARCHIVED, "El artículo de KB está archivado."),
    (ArticleStatus.NOT_FOUND, "No existe el artículo de KB o no tienes acceso a él."),
    (ArticleStatus.FORBIDDEN, "No tienes permiso para consultar este artículo de KB."),
]
UNAVAILABLE = {
    "codigo": "conocimiento_no_disponible",
    "detalle": "No se pudo verificar el artículo en la Base de Conocimiento. Intenta más tarde.",
}
MALFORMED = [
    "KB-128",
    f"{{{ARTICLE}}}",
    f"urn:uuid:{ARTICLE}",
    f" {ARTICLE}",
    f"{ARTICLE} ",
    ARTICLE.replace("-", ""),
    "z" * 36,
]


@pytest.fixture
def fake_kb(monkeypatch):
    server = FakeKnowledge()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("KB_BASE_URL", server.url)
    monkeypatch.setenv("KB_TIMEOUT_SECONDS", "1")
    yield server
    server.shutdown()
    server.server_close()


def body(problem, **changes):
    return {
        "problema_id": problem.pk,
        "titulo": "Certificado SMTP vencido",
        "descripcion": "El servidor SMTP rechaza conexiones TLS.",
        "causa_raiz": "El certificado TLS no se renueva automáticamente.",
        "workaround": "Renovar el certificado a mano.",
    } | changes


def snapshot():
    return (
        list(KnownError.objects.order_by("pk").values()),
        list(Problem.objects.order_by("pk").values()),
    )


def post(client, **changes):
    return client.post(URL, body(ProblemFactory(status="error_conocido"), **changes), format="json")


def patch(client, entry, data):
    return client.patch(f"{URL}{entry.pk}/", data, format="json")


# --- Tabla de resultados de Knowledge, en POST y en PATCH -----------------------------------------


def test_create_links_a_published_article(api, knowledge):
    response = post(api, articulo_kb_id=ARTICLE)
    assert response.status_code == 201 and response.json()["articulo_kb_id"] == ARTICLE
    assert KnownError.objects.get().kb_article_id == ARTICLE
    assert knowledge.calls == [ARTICLE]


def test_patch_links_a_published_article(api, knowledge):
    entry = KnownErrorFactory()
    response = patch(api, entry, {"articulo_kb_id": ARTICLE})
    assert response.status_code == 200 and response.json()["articulo_kb_id"] == ARTICLE
    entry.refresh_from_db()
    assert entry.kb_article_id == ARTICLE and knowledge.calls == [ARTICLE]


@pytest.mark.parametrize(("result", "message"), REJECTIONS)
def test_create_rejects_an_article_knowledge_does_not_confirm(api, knowledge, result, message):
    knowledge.status = result
    problem = ProblemFactory(status="error_conocido")
    before = snapshot()
    response = api.post(URL, body(problem, articulo_kb_id=ARTICLE), format="json")
    assert response.status_code == 400
    assert response.json()["codigo"] == "datos_invalidos"
    assert response.json()["campos"] == {"articulo_kb_id": message}
    assert snapshot() == before and knowledge.calls == [ARTICLE]


@pytest.mark.parametrize(("result", "message"), REJECTIONS)
def test_patch_rejects_an_article_knowledge_does_not_confirm(api, knowledge, result, message):
    knowledge.status = result
    entry = KnownErrorFactory(kb_article_id="KB-1")
    before = snapshot()
    response = patch(api, entry, {"articulo_kb_id": ARTICLE, "activo": False})
    assert response.status_code == 400
    assert response.json()["codigo"] == "datos_invalidos"
    assert response.json()["campos"] == {"articulo_kb_id": message}
    assert snapshot() == before and knowledge.calls == [ARTICLE]


def test_create_with_knowledge_unavailable_is_503_and_saves_nothing(api, knowledge):
    knowledge.status = ArticleStatus.UNAVAILABLE
    problem = ProblemFactory(status="error_conocido")
    before = snapshot()
    response = api.post(URL, body(problem, articulo_kb_id=ARTICLE), format="json")
    assert response.status_code == 503 and response.json() == UNAVAILABLE
    assert snapshot() == before


def test_patch_with_knowledge_unavailable_is_503_and_changes_nothing(api, knowledge):
    knowledge.status = ArticleStatus.UNAVAILABLE
    entry = KnownErrorFactory(kb_article_id="KB-1")
    before = snapshot()
    response = patch(api, entry, {"articulo_kb_id": ARTICLE, "titulo": "Editado"})
    assert response.status_code == 503 and response.json() == UNAVAILABLE
    assert snapshot() == before


# --- Cuándo no se consulta KB ---------------------------------------------------------------------


def test_empty_reference_does_not_query_knowledge(api, knowledge):
    assert post(api, articulo_kb_id="").status_code == 201
    entry = KnownErrorFactory(kb_article_id=ARTICLE)
    response = patch(api, entry, {"articulo_kb_id": ""})
    assert response.status_code == 200 and response.json()["articulo_kb_id"] == ""
    assert knowledge.calls == []


def test_patch_without_the_field_does_not_query_knowledge(api, knowledge):
    entry = KnownErrorFactory(kb_article_id=ARTICLE)
    response = patch(api, entry, {"activo": False})
    assert response.status_code == 200 and response.json()["articulo_kb_id"] == ARTICLE
    assert knowledge.calls == []


# --- Formato --------------------------------------------------------------------------------------


def test_uppercase_uuid_is_checked_and_stored_in_lowercase(api, knowledge):
    response = post(api, articulo_kb_id=ARTICLE.upper())
    assert response.status_code == 201 and response.json()["articulo_kb_id"] == ARTICLE
    entry = KnownErrorFactory()
    assert patch(api, entry, {"articulo_kb_id": ARTICLE.upper()}).status_code == 200
    entry.refresh_from_db()
    assert entry.kb_article_id == ARTICLE and knowledge.calls == [ARTICLE, ARTICLE]


@pytest.mark.parametrize("value", MALFORMED)
def test_malformed_reference_is_400_without_querying_knowledge(api, knowledge, value):
    expected = {"articulo_kb_id": "Debe ser el UUID de un artículo de KB."}
    entry = KnownErrorFactory()
    before = snapshot()
    assert post(api, articulo_kb_id=value).json()["campos"] == expected
    response = patch(api, entry, {"articulo_kb_id": value})
    assert response.status_code == 400 and response.json()["campos"] == expected
    assert knowledge.calls == []
    assert snapshot()[0] == before[0]


# --- Orden: matriz (#478) antes que KB, KB antes del bloqueo --------------------------------------


@pytest.mark.parametrize("role", ["usuario_final", "agente_n2"])
def test_matrix_denial_is_403_without_querying_knowledge(signed_client, knowledge, role):
    client = signed_client(role)
    entry = KnownErrorFactory(problem=ProblemFactory(status="error_conocido", assignee_id="otro"))
    assert post(client, articulo_kb_id=ARTICLE).status_code == 403
    assert patch(client, entry, {"articulo_kb_id": ARTICLE}).status_code == 403
    assert knowledge.calls == []


def test_assigned_n2_can_link_an_article(signed_client, knowledge):
    client = signed_client("agente_n2")
    entry = KnownErrorFactory(
        problem=ProblemFactory(status="error_conocido", assignee_id=client.identity_subject)
    )
    assert patch(client, entry, {"articulo_kb_id": ARTICLE}).status_code == 200
    assert knowledge.calls == [ARTICLE]


@pytest.mark.parametrize("method", ["post", "patch"])
def test_knowledge_is_queried_before_any_row_lock(api, monkeypatch, method):
    executed, locked_when_called = [], []

    def spy(request, article_id):
        locked_when_called.append(any("FOR UPDATE" in sql for sql in executed))
        return ArticleCheck(ArticleStatus.PUBLISHED)

    def record(execute, sql, params, many, context):
        executed.append(sql)
        return execute(sql, params, many, context)

    monkeypatch.setattr("problems.views.check_article_for_request", spy)
    entry = KnownErrorFactory()
    with connection.execute_wrapper(record):
        if method == "post":
            response = post(api, articulo_kb_id=ARTICLE)
        else:
            response = patch(api, entry, {"articulo_kb_id": ARTICLE})
    assert response.status_code in {200, 201}
    assert locked_when_called == [False]
    assert any("FOR UPDATE" in sql for sql in executed)


# --- Integración con el cliente real y Knowledge simulado por HTTP --------------------------------


def test_the_bearer_of_the_request_reaches_knowledge_and_the_id_is_lowercase(api, fake_kb):
    fake_kb.respond(body=article())
    response = post(api, articulo_kb_id=KB_ARTICLE.upper())
    assert response.status_code == 201 and response.json()["articulo_kb_id"] == KB_ARTICLE
    [(path, headers)] = fake_kb.received
    assert path == KB_PATH
    assert headers["Authorization"] == api._credentials["HTTP_AUTHORIZATION"]


@pytest.mark.parametrize(
    ("status", "document", "expected"),
    [
        (200, article(estado="archivado"), 400),
        (404, {}, 400),
        (500, {}, 503),
    ],
)
def test_knowledge_over_http_maps_to_the_api_response(api, fake_kb, status, document, expected):
    fake_kb.respond(status=status, body=document)
    entry = KnownErrorFactory()
    before = snapshot()
    assert patch(api, entry, {"articulo_kb_id": KB_ARTICLE}).status_code == expected
    assert snapshot() == before


def test_without_kb_base_url_linking_an_article_is_503(api):
    response = post(api, articulo_kb_id=ARTICLE)
    assert response.status_code == 503 and response.json() == UNAVAILABLE
    assert not KnownError.objects.exists()
