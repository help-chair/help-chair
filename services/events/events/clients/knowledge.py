"""Cliente de la Base de Conocimiento para la regla 2 (contracts/knowledge/openapi.yaml).

La KB solo responde con la identidad del usuario final: se reenvía su JWT y nunca el de
servicio, para no ampliar la audiencia de los artículos. Cualquier fallo (tiempo límite,
HTTP distinto de 2xx o respuesta mal formada) se informa como KnowledgeUnavailable para que
Eventos continúe con la clasificación normal. Con USE_REAL_KB=false no se consulta la KB.
"""

from dataclasses import dataclass
from uuid import UUID

import httpx
from django.conf import settings

SOLUTIONS_PATH = "/api/knowledge/v1/soluciones/"
USAGE_PATH = "/api/knowledge/v1/articulos/{id}/usos/"
QUERY_MAX_LENGTH = 200


class KnowledgeUnavailable(Exception):
    pass


@dataclass(frozen=True)
class KbArticle:
    ref: str
    title: str
    content: str
    author_ref: str


class KnowledgeClient:
    def __init__(self, *, base_url, timeout, transport=None):
        self.base_url = (base_url or "").rstrip("/")
        self.timeout = timeout
        self.transport = transport

    def find_solution(self, query: str, *, token: str) -> KbArticle | None:
        resp = self._request(
            "GET",
            SOLUTIONS_PATH,
            token=token,
            params={"q": query.strip()[:QUERY_MAX_LENGTH], "page_size": 1},
        )
        try:
            results = resp.json()["results"]
        except (ValueError, KeyError, TypeError):
            raise KnowledgeUnavailable("La KB respondió sin la lista de resultados") from None
        if not isinstance(results, list):
            raise KnowledgeUnavailable("La KB respondió sin la lista de resultados")
        if not results:
            return None
        item = results[0]
        try:
            article = KbArticle(
                ref=str(UUID(item["id"])),
                title=item["titulo"],
                content=item["contenido"],
                author_ref=item.get("autor_id") or "",
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            raise KnowledgeUnavailable("La KB respondió con un artículo mal formado") from None
        if not all(isinstance(value, str) for value in vars(article).values()):
            raise KnowledgeUnavailable("La KB respondió con un artículo mal formado")
        if not article.content.strip():
            return None
        return article

    def register_usage(self, article_ref: str, *, interaction_id, token: str) -> None:
        self._request(
            "POST",
            USAGE_PATH.format(id=article_ref),
            token=token,
            json={"interaccion_id": str(interaction_id)},
        )

    def _request(self, method, path, *, token, **kwargs) -> httpx.Response:
        if not self.base_url:
            raise KnowledgeUnavailable("Falta KNOWLEDGE_URL")
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                resp = client.request(method, self.base_url + path, headers=headers, **kwargs)
        except httpx.TimeoutException as exc:
            raise KnowledgeUnavailable(f"Tiempo límite de {self.timeout:g} s agotado") from exc
        except httpx.HTTPError as exc:
            raise KnowledgeUnavailable(f"Sin conexión con la KB ({type(exc).__name__})") from exc
        if not resp.is_success:
            raise KnowledgeUnavailable(f"La KB respondió HTTP {resp.status_code}")
        return resp


def get_knowledge_client() -> KnowledgeClient | None:
    if not settings.USE_REAL_KB:
        return None
    return KnowledgeClient(base_url=settings.KNOWLEDGE_URL, timeout=settings.KB_TIMEOUT_SECONDS)
