"""KB simulada: atiende con httpx.MockTransport las rutas de contracts/knowledge que usa Eventos.

La búsqueda exige que todas las palabras de `q` aparezcan en el título o el contenido, como la
consulta `plain` de PostgreSQL que usa la KB real. El registro de usos es idempotente por
token e interaccion_id, igual que el contrato (201 la primera vez, 200 al repetir).
"""

import json
import re

import httpx

ARTICLE_ID = "10900000-0000-4000-8000-000000000002"
AUTHOR_ID = "00000000-0000-4000-8000-000000000109"
ARTICLE_TITLE = "No puedo conectarme a la VPN"
ARTICLE_CONTENT = (
    "# VPN de la empresa\n\n"
    "## Síntomas\nEl cliente no conecta desde casa.\n\n"
    "## Solución\n1. Cierra el cliente de VPN.\n2. Vuelve a iniciar sesión.\n\n"
    "## Notas\nSolo aplica a equipos con Windows."
)
SOLUTION_SECTION = "1. Cierra el cliente de VPN.\n2. Vuelve a iniciar sesión."
USAGE_PATH = re.compile(r"/api/knowledge/v1/articulos/([^/]+)/usos/")


def published_article(**overrides) -> dict:
    article = {
        "id": ARTICLE_ID,
        "titulo": ARTICLE_TITLE,
        "contenido": ARTICLE_CONTENT,
        "categoria": "red",
        "estado": "publicado",
        "visibilidad": "empresa",
        "autor_id": AUTHOR_ID,
        "creado_en": "2026-11-21T12:00:00Z",
        "actualizado_en": "2026-11-21T13:00:00Z",
        "publicado_en": "2026-11-21T12:30:00Z",
        "archivado_en": None,
    }
    article.update(overrides)
    return article


def _error(status_code):
    return httpx.Response(status_code, json={"codigo": "error", "detalle": "Error simulado."})


class FakeKnowledgeBase:
    def __init__(self, articles=None):
        self.articles = [published_article()] if articles is None else list(articles)
        self.search_status = 200
        self.search_error = None
        self.usage_status = None
        self.usage_error = None
        self.requests = []
        self.usages = {}
        self.transport = httpx.MockTransport(self.handle)

    @property
    def search_calls(self):
        return [r for r in self.requests if r.url.path == "/api/knowledge/v1/soluciones/"]

    @property
    def usage_calls(self):
        return [r for r in self.requests if USAGE_PATH.fullmatch(r.url.path)]

    def handle(self, request):
        self.requests.append(request)
        if request.method == "GET" and request.url.path == "/api/knowledge/v1/soluciones/":
            return self._search(request)
        usage = USAGE_PATH.fullmatch(request.url.path)
        if request.method == "POST" and usage:
            return self._usage(request, usage.group(1))
        return _error(404)

    def _search(self, request):
        if self.search_error:
            raise self.search_error
        if self.search_status != 200:
            return _error(self.search_status)
        words = request.url.params["q"].lower().split()
        results = [
            article
            for article in self.articles
            if all(word in f"{article['titulo']} {article['contenido']}".lower() for word in words)
        ]
        size = int(request.url.params.get("page_size", 20))
        return httpx.Response(
            200,
            json={"count": len(results), "next": None, "previous": None, "results": results[:size]},
        )

    def _usage(self, request, article_id):
        if self.usage_error:
            raise self.usage_error
        if self.usage_status:
            return _error(self.usage_status)
        interaction = json.loads(request.content)["interaccion_id"]
        key = (request.headers["Authorization"], interaction)
        created = key not in self.usages
        self.usages.setdefault(key, article_id)
        return httpx.Response(
            201 if created else 200,
            json={
                "id": len(self.usages),
                "interaccion_id": interaction,
                "articulo_id": article_id,
                "registrado_en": "2026-11-29T18:00:00Z",
            },
        )
