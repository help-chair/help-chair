"""Cliente de Knowledge (#265) contra HTTP SIMULADO en loopback; no usa una KB real."""

import json
import logging
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from django.core.exceptions import ImproperlyConfigured
from rest_framework.test import APIRequestFactory

from config.environment import knowledge_config
from core import knowledge
from core.knowledge import (
    ArticleCheck,
    ArticleStatus,
    InvalidArticleId,
    check_article,
    check_article_for_request,
)

ARTICLE = str(uuid.uuid4())
PATH = f"/api/knowledge/v1/articulos/{ARTICLE}/"


class FakeKnowledge(ThreadingHTTPServer):
    """Responde lo que cada prueba programa y registra lo que recibe."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.status, self.body, self.headers, self.delay = 200, b"", {}, 0
        self.received = []

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def respond(self, status=200, body=b"", headers=None, delay=0):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.status, self.body, self.headers, self.delay = status, body, headers or {}, delay

    def handle_error(self, request, client_address):
        pass  # El cliente pudo cortar por timeout; no es un fallo de la prueba.


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        server = self.server
        server.received.append((self.path, dict(self.headers)))
        if self.path.startswith("/elsewhere"):
            self.send_response(200)
            self.end_headers()
            return
        time.sleep(server.delay)
        self.send_response(server.status)
        for name, value in server.headers.items():
            self.send_header(name, value.replace("{url}", server.url))
        self.send_header("Content-Length", str(len(server.body)))
        self.end_headers()
        self.wfile.write(server.body)

    def log_message(self, format, *args):
        pass


@pytest.fixture
def kb(monkeypatch):
    server = FakeKnowledge()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("KB_BASE_URL", server.url)
    monkeypatch.setenv("KB_TIMEOUT_SECONDS", "1")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def token():
    # Valor opaco sintético: el cliente no lo decodifica, solo lo reenvía.
    return f"synthetic.{secrets.token_urlsafe(24)}.token"


def article(**changes):
    return {
        "id": ARTICLE,
        "titulo": "Artículo sintético",
        "contenido": "Datos ficticios.",
        "categoria": None,
        "estado": "publicado",
        "visibilidad": "soporte",
        "autor_id": None,
        "creado_en": "2026-11-21T12:00:00Z",
        "actualizado_en": "2026-11-21T12:00:00Z",
        "publicado_en": "2026-11-21T12:00:00Z",
        "archivado_en": None,
    } | changes


def unavailable(reason):
    return ArticleCheck(ArticleStatus.UNAVAILABLE, reason)


# --- Formato del UUID: no se consulta Knowledge ---------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "",
        "KB-128",
        "cualquier texto 123",
        f"{{{ARTICLE}}}",
        f"{{{ARTICLE.upper()}}}",
        ARTICLE.replace("-", ""),
        f" {ARTICLE[1:]}",
        f"urn:uuid:{ARTICLE}",
        f"URN:UUID:{ARTICLE.upper()}",
        f"{ARTICLE} ",
        "z" * 36,
        None,
        123,
    ],
)
def test_malformed_or_empty_reference_raises_without_calling_knowledge(kb, token, value):
    with pytest.raises(InvalidArticleId):
        check_article(value, f"Bearer {token}")
    assert kb.received == []


def test_uppercase_reference_is_normalized_to_lowercase(kb, token):
    assert knowledge.canonical_article_id(ARTICLE.upper()) == ARTICLE
    kb.respond(body=article())
    assert check_article(ARTICLE.upper(), f"Bearer {token}") == ArticleCheck(
        ArticleStatus.PUBLISHED
    )
    assert [path for path, _ in kb.received] == [PATH]


# --- Estados del artículo -------------------------------------------------------------------------


@pytest.mark.parametrize("visibility", ["empresa", "soporte"])
def test_published_article_is_linkable_and_forwards_only_the_bearer(kb, token, visibility):
    kb.respond(body=article(visibilidad=visibility))
    result = check_article(ARTICLE, f"Bearer {token}")
    assert result == ArticleCheck(ArticleStatus.PUBLISHED)
    assert result.is_linkable
    [(path, headers)] = kb.received
    assert path == PATH
    assert headers["Authorization"] == f"Bearer {token}"
    assert headers["Accept"] == "application/json"


@pytest.mark.parametrize(
    ("state", "expected"),
    [("borrador", ArticleStatus.DRAFT), ("archivado", ArticleStatus.ARCHIVED)],
)
def test_draft_and_archived_articles_are_not_linkable(kb, token, state, expected):
    kb.respond(body=article(estado=state))
    result = check_article(ARTICLE, f"Bearer {token}")
    assert result == ArticleCheck(expected)
    assert not result.is_linkable


@pytest.mark.parametrize(
    ("status", "expected"),
    [(404, ArticleStatus.NOT_FOUND), (403, ArticleStatus.FORBIDDEN)],
)
def test_not_found_and_forbidden_keep_their_own_result(kb, token, status, expected):
    kb.respond(status, {"codigo": "x", "detalle": "y"})
    result = check_article(ARTICLE, f"Bearer {token}")
    assert result == ArticleCheck(expected)
    assert not result.is_linkable


# --- Knowledge no disponible: nunca se finge una validación ---------------------------------------


def test_knowledge_rejecting_the_token_is_unavailable(kb, token):
    kb.respond(401, {"codigo": "no_autenticado", "detalle": "x"}, {"WWW-Authenticate": "Bearer"})
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("http_401")


def test_timeout_is_unavailable(kb, token):
    kb.respond(body=article(), delay=2)
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("timeout")


def test_knowledge_down_is_unavailable(kb, token, monkeypatch):
    port = kb.server_address[1]
    kb.shutdown()
    kb.server_close()
    monkeypatch.setenv("KB_BASE_URL", f"http://127.0.0.1:{port}")
    # Windows reintenta el SYN rechazado ~2 s: con margen, se distingue de un timeout.
    monkeypatch.setenv("KB_TIMEOUT_SECONDS", "10")
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("conexion")


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_server_errors_are_unavailable(kb, token, status):
    kb.respond(status, {"codigo": "servicio_no_disponible", "detalle": "x"})
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("http_5xx")


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_redirect_is_not_followed_and_the_token_does_not_travel(kb, token, status):
    kb.respond(status, headers={"Location": "{url}/elsewhere"})
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("redireccion")
    assert [path for path, _ in kb.received] == [PATH]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"{no es json", "json_invalido"),
        (b"\xff\xfe", "json_invalido"),
        (json.dumps([article()]).encode(), "respuesta_invalida"),
        (json.dumps(article(id=str(uuid.uuid4()))).encode(), "id_distinto"),
        (json.dumps(article(id=ARTICLE.upper())).encode(), "id_distinto"),
        (json.dumps(article(id=None)).encode(), "id_distinto"),
        (json.dumps(article(estado="retirado")).encode(), "respuesta_invalida"),
        (json.dumps(article(estado=["publicado"])).encode(), "respuesta_invalida"),
        (json.dumps(article(visibilidad="internet")).encode(), "respuesta_invalida"),
        (json.dumps(article(visibilidad=None)).encode(), "respuesta_invalida"),
    ],
)
def test_unexpected_documents_are_unavailable(kb, token, body, reason):
    kb.respond(body=body)
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable(reason)


def test_oversized_body_is_unavailable(kb, token):
    kb.respond(body=b" " * (knowledge.MAX_BODY + 1))
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("cuerpo_excesivo")


@pytest.mark.parametrize("status", [400, 409, 429])
def test_other_client_errors_from_knowledge_are_unavailable(kb, token, status):
    kb.respond(status, {"codigo": "x", "detalle": "y"})
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable(f"http_{status}")


def test_unexpected_success_status_is_unavailable(kb, token):
    kb.respond(204)
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("http_204")


def test_environment_proxies_are_ignored(kb, token, monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    kb.respond(body=article())
    assert check_article(ARTICLE, f"Bearer {token}") == ArticleCheck(ArticleStatus.PUBLISHED)


# --- Configuración --------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", " "])
def test_missing_base_url_is_unavailable_without_network(kb, token, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("KB_BASE_URL")
    else:
        monkeypatch.setenv("KB_BASE_URL", value)
    with pytest.raises(ImproperlyConfigured, match="^KB_BASE_URL$"):
        knowledge_config()
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("configuracion")
    assert kb.received == []


@pytest.mark.parametrize(
    "url",
    [
        "ftp://kb.test",
        "kb.test:8006",
        "https:///api",
        "https://user@kb.test",
        "https://user:pass@kb.test",
        "https://kb.test?",
        "https://kb.test/?next=1",
        "https://kb.test#frag",
        "https://kb.test:0",
        "https://kb.test:65536",
        "https://kb.test:bad",
        "https://[broken",
        "https://kb.test ",
        "https://kb.\ttest",
    ],
)
def test_invalid_base_url_is_rejected_safely(kb, token, monkeypatch, url):
    monkeypatch.setenv("KB_BASE_URL", url)
    with pytest.raises(ImproperlyConfigured, match="^KB_BASE_URL$"):
        knowledge_config()
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("configuracion")
    assert kb.received == []


@pytest.mark.parametrize(
    ("url", "base"),
    [
        ("http://knowledge:8006", "http://knowledge:8006"),
        ("https://kb.test/", "https://kb.test"),
        ("https://gateway.test/kb/", "https://gateway.test/kb"),
    ],
)
def test_valid_base_url_and_default_timeout(monkeypatch, url, base):
    monkeypatch.setenv("KB_BASE_URL", url)
    monkeypatch.delenv("KB_TIMEOUT_SECONDS", raising=False)
    assert knowledge_config() == {"base_url": base, "timeout": 3}


def test_base_url_path_prefix_is_kept(kb, token, monkeypatch):
    monkeypatch.setenv("KB_BASE_URL", f"{kb.url}/kb/")
    kb.respond(404, {"codigo": "no_encontrado", "detalle": "x"})
    check_article(ARTICLE, f"Bearer {token}")
    assert [path for path, _ in kb.received] == [f"/kb{PATH}"]


@pytest.mark.parametrize(("value", "expected"), [("1", 1), ("10", 10)])
def test_timeout_accepts_one_to_ten_seconds(monkeypatch, value, expected):
    monkeypatch.setenv("KB_BASE_URL", "https://kb.test")
    monkeypatch.setenv("KB_TIMEOUT_SECONDS", value)
    assert knowledge_config()["timeout"] == expected


@pytest.mark.parametrize("value", ["0", "-1", "11", "abc", "2.5", ""])
def test_timeout_out_of_range_is_rejected(kb, token, monkeypatch, value):
    monkeypatch.setenv("KB_TIMEOUT_SECONDS", value)
    with pytest.raises(ImproperlyConfigured, match="^KB_TIMEOUT_SECONDS$"):
        knowledge_config()
    assert check_article(ARTICLE, f"Bearer {token}") == unavailable("configuracion")
    assert kb.received == []


# --- Credencial -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        "",
        b"",
        "Bearer",
        "Bearer ",
        "Basic dXNlcjpwYXNz",
        "Bearer a b",
        "Bearer a\r\nX-Injected: 1",
        "Bearer tökén",
        b"Bearer \xff",
        "Bearer " + "a" * (knowledge.MAX_TOKEN + 1),
        123,
    ],
)
def test_missing_or_malformed_credential_never_reaches_knowledge(kb, authorization):
    assert check_article(ARTICLE, authorization) == unavailable("identidad")
    assert kb.received == []


def test_bytes_header_and_scheme_case_are_accepted(kb, token):
    kb.respond(body=article())
    assert check_article(ARTICLE, f"bearer {token}".encode()).is_linkable
    assert kb.received[0][1]["Authorization"] == f"Bearer {token}"


def incoming(token=None, validated=False):
    """Petición de Django como la recibe una vista; ``validated`` simula la autenticación DRF."""
    headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
    request = APIRequestFactory().get("/api/problems/v1/errores-conocidos/", **headers)
    if validated:
        request.successful_authenticator, request.auth = object(), {"sub": "synthetic"}
    return request


def test_request_without_validated_identity_does_not_forward_its_header(kb, token):
    assert check_article_for_request(incoming(token), ARTICLE) == unavailable("identidad")
    assert kb.received == []


def test_request_with_validated_identity_forwards_the_same_bearer(kb, token):
    kb.respond(body=article(estado="archivado"))
    result = check_article_for_request(incoming(token, validated=True), ARTICLE)
    assert result == ArticleCheck(ArticleStatus.ARCHIVED)
    assert kb.received[0][1]["Authorization"] == f"Bearer {token}"


def test_request_with_malformed_reference_raises_before_anything(kb, token):
    with pytest.raises(InvalidArticleId):
        check_article_for_request(incoming(token, validated=True), "KB-128")
    assert kb.received == []


# --- Logs -----------------------------------------------------------------------------------------


def test_token_and_destination_never_reach_the_logs(kb, token, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    cases = [
        lambda: kb.respond(503, b"Bearer " + token.encode()),
        lambda: kb.respond(302, headers={"Location": "{url}/elsewhere"}),
        lambda: kb.respond(body=b"{" + token.encode()),
        lambda: kb.respond(401, b""),
        lambda: kb.respond(body=article(), delay=2),
    ]
    results = []
    for program in cases:
        program()
        results.append(check_article(ARTICLE, f"Bearer {token}"))
    monkeypatch.setenv("KB_BASE_URL", "https://user:secret@kb.test")
    results.append(check_article(ARTICLE, f"Bearer {token}"))
    assert {result.status for result in results} == {ArticleStatus.UNAVAILABLE}
    assert len(caplog.records) == len(results)
    logged = caplog.text + " ".join(map(repr, results))
    for private in (token, "Bearer", "Authorization", kb.url, "127.0.0.1", "secret", ARTICLE):
        assert private not in logged
    assert all(
        record.getMessage().startswith("knowledge_unavailable reason=") for record in caplog.records
    )
