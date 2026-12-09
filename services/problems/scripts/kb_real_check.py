"""Prueba manual de #265 contra Accesos, Knowledge y Problems reales.

NO corre en la suite normal: está fuera de tests/, que es lo único que recoge pytest.
Solo usa la biblioteca estándar. Los tokens llegan por entorno y nunca se imprimen; la salida
solo trae códigos HTTP, códigos de error, mensajes de campo y UUIDs de datos sintéticos.

    KB_EDITOR_TOKEN=...    JWT de Accesos con publicar/archivar en KB (N2 o admin).
    PROBLEMS_TOKEN=...     JWT de Accesos que puede escribir errores conocidos.
    KB_CATEGORY=...        Categoría activa en KB (publicar la exige).

    python scripts/kb_real_check.py articles    # escenario A; imprime los UUIDs
    python scripts/kb_real_check.py known-errors PUBLICADO BORRADOR ARCHIVADO OTRO
    python scripts/kb_real_check.py knowledge-down PUBLICADO   # con knowledge detenido
    python scripts/kb_real_check.py knowledge-back PUBLICADO   # con knowledge de vuelta

``OTRO`` es un segundo artículo publicado para el PATCH del caso 8.
"""

import json
import os
import sys
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

KB = os.environ.get("KB_URL", "http://127.0.0.1:8006") + "/api/knowledge/v1"
PB = os.environ.get("PROBLEMS_URL", "http://127.0.0.1:8005") + "/api/problems/v1"
MARK = f"kb265-{uuid.uuid4().hex[:8]}"  # título único para contar lo guardado por la API


def call(method, url, token_var, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = Request(url, data=data, method=method)
    request.add_header("Authorization", "Bearer " + os.environ[token_var])
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urlopen(request, timeout=15) as reply:
            return reply.status, json.loads(reply.read() or b"null")
    except HTTPError as error:
        try:
            return error.code, json.loads(error.read() or b"null")
        finally:
            error.close()


def kb(method, path, body=None):
    return call(method, KB + path, "KB_EDITOR_TOKEN", body)


def pb(method, path, body=None):
    return call(method, PB + path, "PROBLEMS_TOKEN", body)


def new_article(label):
    status, body = kb(
        "POST",
        "/articulos/",
        {
            "titulo": f"Artículo sintético {label} {MARK}",
            "contenido": "Contenido ficticio para la prueba de integración de #265.",
            "categoria": os.environ["KB_CATEGORY"],
            "visibilidad": "empresa",
        },
    )
    assert status == 201, (label, status, body)
    return body["id"]


def articles():
    published, other = new_article("publicado"), new_article("publicado-2")
    draft, archived = new_article("borrador"), new_article("archivado")
    for article in (published, other):
        status, body = kb("POST", f"/articulos/{article}/publicar/", {})
        assert status == 200 and body["estado"] == "publicado", (status, body)
    status, body = kb("POST", f"/articulos/{archived}/archivar/", {})
    assert status == 200 and body["estado"] == "archivado", (status, body)
    for article, expected in [
        (published, "publicado"),
        (other, "publicado"),
        (draft, "borrador"),
        (archived, "archivado"),
    ]:
        status, body = kb("GET", f"/articulos/{article}/")
        print(f"A  {expected:<10} {article}  GET KB -> {status} estado={body.get('estado')}")
    print("UUIDS", published, draft, archived, other)


def problem():
    status, body = pb(
        "POST",
        "/problemas/",
        {"titulo": f"Problema sintético {MARK}", "descripcion": "Datos ficticios de #265."},
    )
    assert status == 201, (status, body)
    return body["id"]


def known_error(problem_id, article):
    return pb(
        "POST",
        "/errores-conocidos/",
        {
            "problema_id": problem_id,
            "titulo": f"Error conocido {MARK}",
            "descripcion": "Datos ficticios.",
            "causa_raiz": "Causa ficticia.",
            "workaround": "Alternativa ficticia.",
            "articulo_kb_id": article,
        },
    )


def saved(query=f"?q={MARK}"):
    status, body = pb("GET", f"/errores-conocidos/{query}")
    assert status == 200, status
    return body["count"]


def show(case, expected, status, body):
    if isinstance(body, dict) and "codigo" in body:
        detail = f"codigo={body['codigo']}"
        if "campos" in body:
            detail += f" campos={json.dumps(body['campos'], ensure_ascii=False)}"
        else:
            detail += f" detalle={body['detalle']}"
    else:
        detail = f"articulo_kb_id={body.get('articulo_kb_id')!r}"
    print(f"B{case:<3} esperado {expected:<4} obtenido {status}  {detail}")
    return body


def known_errors(published, draft, archived, other):
    problem_id = problem()
    first = show(1, "201", *known_error(problem_id, published))
    show(2, "201", *known_error(problem_id, published.upper()))
    show(3, "400", *known_error(problem_id, draft))
    show(4, "400", *known_error(problem_id, archived))
    show(5, "400", *known_error(problem_id, str(uuid.uuid4())))
    show(6, "400", *known_error(problem_id, "KB-128"))
    show(7, "201", *known_error(problem_id, ""))
    show("8a", "200", *pb("PATCH", f"/errores-conocidos/{first['id']}/", {"articulo_kb_id": other}))
    show("8b", "200", *pb("PATCH", f"/errores-conocidos/{first['id']}/", {"activo": False}))
    print(f"guardados con la marca {MARK}: {saved()} (esperado 3: casos 1, 2 y 7)")


def knowledge_down(published):
    problem_id = problem()
    before = saved(""), saved()
    show(9, "503", *known_error(problem_id, published))
    after = saved(""), saved()
    print(f"errores conocidos (total, con la marca): antes={before} después={after}")


def knowledge_back(published):
    show("9b", "201", *known_error(problem(), published))


if __name__ == "__main__":
    commands = {"articles": articles, "known-errors": known_errors}
    commands["knowledge-down"] = knowledge_down
    commands["knowledge-back"] = knowledge_back
    command, *values = sys.argv[1:]
    commands[command](*values)
