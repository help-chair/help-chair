"""Pruebas de contrato (#278): la API real contra ``contracts/problems/openapi.yaml``.

schemathesis genera peticiones válidas para cada operación del contrato y las manda a la
aplicación WSGI en memoria, sin servidor externo y contra la BD de pruebas de PostgreSQL. En cada
respuesta comprueba que no haya errores 500, que el código HTTP esté declarado en el contrato y que
el cuerpo y los encabezados tengan la forma declarada para ese código.

- Las rutas con ``{id}`` usan objetos que existen; así se prueban las respuestas 200/201 y no solo
  el 404. El 404 ya lo cubren las pruebas de cada endpoint.
- Se manda un JWT RS256 de prueba (clave efímera y JWKS simulado, como en ``tests/test_jwks.py``).
- El contrato exige ``bearerAuth``, pero el servicio aún no valida el JWT (TODO Fase 3 en
  ``config/settings.py``). Mientras no haya clases de autenticación se omite la comprobación de
  401 sin token (``ignored_auth``); se activa sola cuando ``DEFAULT_AUTHENTICATION_CLASSES``
  deje de estar vacía.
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
from tests.factories import KnownErrorFactory, ProblemFactory, ProblemIncidentFactory

CONTRATO = Path(__file__).resolve().parents[3] / "contracts/problems/openapi.yaml"

esquema = schemathesis.openapi.from_path(str(CONTRATO))
esquema.app = application
esquema.config.generation = GenerationConfig(
    modes=[GenerationMode.POSITIVE], max_examples=20, allow_x00=False, deterministic=True
)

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
        "rol": "agente_n2",
        "permisos": ["tickets:ver", "tickets:atender", "tickets:escalar"],
        "token_type": "access",
    }
    yield jwt.encode(claims, CLAVE, algorithm="RS256", headers={"kid": "contrato"})
    jwks.key_cache.cache_clear()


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
def existentes(db):
    problema = ProblemFactory()
    ProblemIncidentFactory(problem=problema, incident_id="TCK-1045")
    error = KnownErrorFactory()
    return {"problema": problema.pk, "incidente": "TCK-1045", "error": error.pk}


@esquema.parametrize()
@pytest.mark.django_db
@settings(deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_la_api_cumple_el_contrato(case, token, existentes):
    if "id" in case.path_parameters:
        es_error = "/errores-conocidos/" in case.path
        case.path_parameters["id"] = existentes["error" if es_error else "problema"]
    if "incidente_id" in case.path_parameters:
        case.path_parameters["incidente_id"] = existentes["incidente"]
    if isinstance(case.body, dict) and "problema_id" in case.body:
        # Un problema_id inexistente es un 400 por diseño del contrato, no un fallo.
        case.body["problema_id"] = existentes["problema"]
    case.call_and_validate(
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {token}"},
        excluded_checks=[] if AUTENTICACION_ACTIVA else [ignored_auth],
    )
