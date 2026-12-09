"""Cliente REST de Knowledge para comprobar un artículo por UUID (#265).

Lo usan el alta y el PATCH de errores conocidos para validar ``articulo_kb_id``; la política
está en docs/kb-reference-validation.md.
"""

import json
import logging
import uuid
from dataclasses import dataclass
from enum import StrEnum
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from django.core.exceptions import ImproperlyConfigured
from rest_framework.authentication import get_authorization_header

from config.environment import knowledge_config
from core.jwks import NoRedirect

logger = logging.getLogger(__name__)

ARTICLE_PATH = "/api/knowledge/v1/articulos/{}/"
MAX_BODY = 1_048_576
MAX_TOKEN = 16384
VISIBILITIES = frozenset({"empresa", "soporte"})


class ArticleStatus(StrEnum):
    PUBLISHED = "publicado"
    DRAFT = "borrador"
    ARCHIVED = "archivado"
    NOT_FOUND = "no_encontrado"
    FORBIDDEN = "sin_permiso"
    UNAVAILABLE = "no_disponible"


STATES = {
    "publicado": ArticleStatus.PUBLISHED,
    "borrador": ArticleStatus.DRAFT,
    "archivado": ArticleStatus.ARCHIVED,
}


@dataclass(frozen=True)
class ArticleCheck:
    status: ArticleStatus
    # Solo en no_disponible: causa interna estable, sin URL, cabeceras ni credenciales.
    reason: str = ""

    @property
    def is_linkable(self):
        """Solo un artículo publicado confirmado por Knowledge sirve como referencia."""
        return self.status is ArticleStatus.PUBLISHED


class InvalidArticleId(ValueError):
    """No es el UUID canónico de un artículo; no se consulta Knowledge."""


def canonical_article_id(value):
    """UUID de 36 caracteres con guiones, devuelto en minúsculas como lo devuelve Knowledge.

    Solo normaliza mayúsculas a minúsculas: llaves, ``urn:uuid:``, espacios o el UUID sin
    guiones siguen siendo inválidos.
    """
    if not isinstance(value, str) or len(value) != 36:
        raise InvalidArticleId
    value = value.lower()
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        raise InvalidArticleId from None
    if str(parsed) != value:
        raise InvalidArticleId
    return value


def bearer_header(value):
    """``Bearer <token>`` sin espacios ni caracteres de control; si no, None."""
    if isinstance(value, bytes):
        try:
            value = value.decode("ascii")
        except UnicodeDecodeError:
            return None
    if not isinstance(value, str):
        return None
    scheme, _, token = value.partition(" ")
    if (
        scheme.lower() != "bearer"
        or not token
        or len(token) > MAX_TOKEN
        or any(not 33 <= ord(c) <= 126 for c in token)
    ):
        return None
    return f"Bearer {token}"


def unavailable(reason):
    logger.warning("knowledge_unavailable reason=%s", reason)
    return ArticleCheck(ArticleStatus.UNAVAILABLE, reason)


def from_error_status(code):
    if code == 404:
        return ArticleCheck(ArticleStatus.NOT_FOUND)
    if code == 403:
        return ArticleCheck(ArticleStatus.FORBIDDEN)
    if 300 <= code < 400:
        return unavailable("redireccion")
    if code >= 500:
        return unavailable("http_5xx")
    return unavailable(f"http_{code}")


def from_document(body, article_id):
    if len(body) > MAX_BODY:
        return unavailable("cuerpo_excesivo")
    try:
        document = json.loads(body)
    except (ValueError, RecursionError):
        return unavailable("json_invalido")
    if not isinstance(document, dict):
        return unavailable("respuesta_invalida")
    if document.get("id") != article_id:
        return unavailable("id_distinto")
    state, visibility = document.get("estado"), document.get("visibilidad")
    if not isinstance(state, str) or state not in STATES:
        return unavailable("respuesta_invalida")
    if not isinstance(visibility, str) or visibility not in VISIBILITIES:
        return unavailable("respuesta_invalida")
    return ArticleCheck(STATES[state])


def check_article(article_id, authorization):
    """Consulta el artículo en ``KB_BASE_URL`` con la credencial ya validada del usuario.

    Lanza ``InvalidArticleId`` antes de cualquier red. Nunca da por buena una referencia
    que Knowledge no confirmó: cualquier fallo es ``no_disponible``.
    """
    article_id = canonical_article_id(article_id)
    header = bearer_header(authorization)
    if header is None:
        return unavailable("identidad")
    try:
        config = knowledge_config()
    except ImproperlyConfigured:
        return unavailable("configuracion")
    # El destino sale solo del entorno; la ruta, del UUID ya validado.
    request = Request(
        config["base_url"] + ARTICLE_PATH.format(article_id),
        headers={"Accept": "application/json", "Authorization": header},
    )
    # Sin proxies del entorno ni redirecciones: el token no puede salir hacia otro destino.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=config["timeout"]) as reply:
            code = reply.status
            body = reply.read(MAX_BODY + 1)
    except HTTPError as error:
        error.close()
        return from_error_status(error.code)
    except TimeoutError:
        return unavailable("timeout")
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            return unavailable("timeout")
        return unavailable("conexion")
    except (OSError, HTTPException, ValueError):
        return unavailable("conexion")
    if code != 200:
        return unavailable(f"http_{code}")
    return from_document(body, article_id)


def check_article_for_request(request, article_id):
    """Reenvía solo la credencial que la autenticación de Problems ya aceptó."""
    if (
        getattr(request, "successful_authenticator", None) is None
        or getattr(request, "auth", None) is None
    ):
        return check_article(article_id, None)
    return check_article(article_id, get_authorization_header(request))
