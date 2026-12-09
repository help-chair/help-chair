"""Protección por defecto aun antes de integrar #381; sin política de negocio ficticia."""

from importlib import import_module

import pytest
from django.utils.functional import SimpleLazyObject
from rest_framework.test import APIClient

from config.environment import identity_config
from core import authentication, jwks
from core.permissions import OPERATION_PERMISSIONS


def test_missing_identity_is_401_without_import_or_network(monkeypatch):
    def forbidden(*args):
        pytest.fail("Sin Bearer no debe cargar el validador ni JWKS")

    monkeypatch.setattr(authentication, "import_module", forbidden)
    monkeypatch.setattr(jwks, "download_keys", forbidden)
    response = APIClient().get("/api/problems/v1/problemas/")
    assert response.status_code == 401 and response.json()["codigo"] == "no_autenticado"
    assert response["WWW-Authenticate"] == "Bearer"


def test_missing_validator_is_safe_503_and_does_not_query_database(settings, monkeypatch):
    settings.ACCESS_IDENTITY = {"company": "synthetic"}

    def missing(name):
        raise ModuleNotFoundError(name="core.identity")

    monkeypatch.setattr(authentication, "import_module", missing)
    response = APIClient().get("/api/problems/v1/problemas/", HTTP_AUTHORIZATION="Bearer invalid")
    assert response.status_code == 503
    assert response.json() == {
        "codigo": "identidad_no_disponible",
        "detalle": "La verificación de identidad no está disponible.",
    }


@pytest.mark.parametrize("variable", ["JWKS_URL", "JWT_ISSUER", "EMPRESA_ID"])
def test_missing_configuration_fails_closed(settings, monkeypatch, variable):
    monkeypatch.delenv(variable, raising=False)
    settings.ACCESS_IDENTITY = SimpleLazyObject(identity_config)
    response = APIClient().get("/api/problems/v1/problemas/", HTTP_AUTHORIZATION="Bearer invalid")
    assert response.status_code == 503 and response.json()["codigo"] == "identidad_no_disponible"


@pytest.mark.django_db
def test_health_with_bad_bearer_needs_neither_identity_config_nor_jwks(settings, monkeypatch):
    def forbidden(*args):
        pytest.fail("Health no debe importar identidad, configurar contexto ni descargar JWKS")

    settings.ACCESS_IDENTITY = SimpleLazyObject(forbidden)
    monkeypatch.setattr(authentication, "import_module", forbidden)
    monkeypatch.setattr(jwks, "download_keys", forbidden)
    for path in ("/health/live", "/health/ready"):
        assert APIClient().get(path, HTTP_AUTHORIZATION="Bearer invalid").status_code == 200


def test_all_operations_have_explicit_existing_permissions():
    assert len(OPERATION_PERMISSIONS) == 12
    assert all(
        isinstance(required, frozenset) and required for required in OPERATION_PERMISSIONS.values()
    )
    assert (
        import_module("config.settings").REST_FRAMEWORK["EXCEPTION_HANDLER"]
        == "core.errors.handle_exception"
    )
