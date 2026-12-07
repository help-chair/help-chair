"""Pruebas de contrato (#278): la API real contra ``contracts/knowledge/openapi.yaml``.

schemathesis genera peticiones válidas para cada operación del contrato y las manda a la
aplicación WSGI en memoria, sin servidor externo y contra la BD de pruebas de PostgreSQL. En cada
respuesta comprueba que no haya errores 500, que el código HTTP esté declarado en el contrato y que
el cuerpo y los encabezados tengan la forma declarada para ese código.

- ``/soluciones/`` y el parámetro ``q`` de ``/articulos/`` todavía no están implementados (#275):
  se excluyen aquí y hay que quitar esas dos exclusiones cuando #275 llegue a develop.
- Las rutas con ``{id}`` usan un artículo que existe; así se prueban las respuestas 200 y no solo
  el 404. El 404 ya lo cubren las pruebas de cada endpoint.
- Se manda un JWT RS256 de prueba (clave efímera y JWKS simulado, como en las pruebas de
  identidad). Se usa la matriz productiva adoptada, sin sustituir permisos.
- Mientras el servicio no tenga clases de autenticación se omite la comprobación de 401 sin token
  (``ignored_auth``); se activa sola cuando ``DEFAULT_AUTHENTICATION_CLASSES`` deje de estar vacía.
"""

import time
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
import schemathesis
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.signals import request_finished, request_started
from django.db import close_old_connections
from hypothesis import HealthCheck, settings
from rest_framework.settings import api_settings
from schemathesis.config import GenerationConfig
from schemathesis.generation import GenerationMode
from schemathesis.specs.openapi.checks import ignored_auth

from config.wsgi import application
from core import jwks
from tests.factories import ArticleFactory

CONTRATO = Path(__file__).resolve().parents[3] / "contracts/knowledge/openapi.yaml"

esquema = schemathesis.openapi.from_path(str(CONTRATO))
esquema.app = application
esquema.config.generation = GenerationConfig(
    modes=[GenerationMode.POSITIVE], max_examples=20, allow_x00=False, deterministic=True
)
# Pendiente de #275: quitar esta exclusión cuando /soluciones/ esté implementada.
implementadas = esquema.exclude(path_regex=r"/soluciones/$")

CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
IDENTIDAD = {
    "url": "https://accesos.test/.well-known/jwks.json",
    "issuer": "accesos-ci",
    "company": "empresa-ci",
}
AUTENTICACION_ACTIVA = bool(api_settings.DEFAULT_AUTHENTICATION_CLASSES)


@pytest.fixture
def token(settings, monkeypatch):
    """JWT de prueba firmado con una clave efímera; las claves se sirven con un JWKS simulado."""
    settings.ACCESS_IDENTITY = IDENTIDAD
    publica = jwt.algorithms.RSAAlgorithm.to_jwk(CLAVE.public_key(), as_dict=True)
    publica.update(kid="contrato", alg="RS256", use="sig")
    monkeypatch.setattr(jwks, "download_keys", lambda url: {"keys": [publica]})
    jwks.key_cache.cache_clear()
    ahora = int(time.time())
    claims = {
        "sub": str(uuid4()),
        "iat": ahora - 1,
        "exp": ahora + 600,
        "iss": IDENTIDAD["issuer"],
        "empresa": IDENTIDAD["company"],
        "rol": "administrador",
        "permisos": ["tickets:ver", "tickets:atender", "tickets:escalar"],
        "token_type": "access",
    }
    yield jwt.encode(claims, CLAVE, algorithm="RS256", headers={"kid": "contrato"})
    jwks.key_cache.cache_clear()


@pytest.fixture
def politica(request):
    """Asociación de ensayo de permisos, si el servicio ya la define (activación de identidad)."""
    try:
        request.getfixturevalue("article_test_policy")
    except pytest.FixtureLookupError:
        pass


@pytest.fixture(autouse=True)
def conexion_abierta():
    """Igual que el cliente de pruebas de Django: que cada petición no cierre la conexión de la BD.

    Sin esto, la petición WSGI cierra la conexión dentro de la transacción de la prueba.
    """
    request_started.disconnect(close_old_connections)
    request_finished.disconnect(close_old_connections)
    yield
    request_started.connect(close_old_connections)
    request_finished.connect(close_old_connections)


@pytest.fixture
def existente(db):
    # Con autor: un borrador sin autor no es publicable y publicar respondería 400 a datos válidos.
    return ArticleFactory(author_id=uuid4())


@implementadas.parametrize()
@pytest.mark.django_db
@settings(deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_la_api_cumple_el_contrato(case, token, politica, existente):
    if "id" in case.path_parameters:
        case.path_parameters["id"] = str(existente.pk)
    if case.query and "q" in case.query:
        # Pendiente de #275: hoy la API responde 400 a ``q`` a propósito.
        del case.query["q"]
    if "/metricas/" in case.path:
        # OpenAPI no expresa hasta >= desde ni el máximo de 366 días: se fija un rango válido.
        case.query = {**(case.query or {}), "desde": "2026-11-01", "hasta": "2026-11-30"}
    if isinstance(case.body, dict) and "categoria" in case.body:
        case.body["categoria"] = existente.category.code
    case.call_and_validate(
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {token}"},
        excluded_checks=[] if AUTENTICACION_ACTIVA else [ignored_auth],
    )
