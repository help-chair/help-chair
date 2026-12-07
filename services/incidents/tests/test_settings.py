"""Configuración por variables de entorno: JWT y SLA."""

import importlib
import os
from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured


def load_settings(**env):
    base = {"DEBUG": "true", "JWT_JWKS_URL": "", "JWT_PUBLIC_KEY": "", "JWT_AUTH_ENABLED": ""}
    with patch.dict(os.environ, {**base, **env}):
        import config.settings as module

        return importlib.reload(module)


@pytest.fixture(autouse=True)
def restore():
    yield
    load_settings()


def test_sin_clave_el_jwt_queda_apagado():
    assert load_settings().JWT_AUTH_ENABLED is False


def test_con_jwks_el_jwt_se_activa_solo_aunque_la_bandera_este_vacia():
    module = load_settings(JWT_JWKS_URL="http://access/.well-known/jwks.json")
    assert module.JWT_AUTH_ENABLED is True
    assert module.SIMPLE_JWT["JWK_URL"] == "http://access/.well-known/jwks.json"


def test_bandera_explicita_apaga_el_jwt():
    module = load_settings(JWT_JWKS_URL="http://access/jwks.json", JWT_AUTH_ENABLED="false")
    assert module.JWT_AUTH_ENABLED is False


def test_jwt_activo_sin_clave_falla():
    with pytest.raises(ImproperlyConfigured):
        load_settings(JWT_AUTH_ENABLED="true")


def test_no_se_aceptan_dos_claves():
    with pytest.raises(ImproperlyConfigured):
        load_settings(JWT_JWKS_URL="http://a/jwks.json", JWT_PUBLIC_KEY="pem")


def test_sin_smtp_los_correos_van_al_log():
    module = load_settings(EMAIL_HOST="")
    assert module.EMAIL_BACKEND.endswith("console.EmailBackend")
    module = load_settings(EMAIL_HOST="mailpit")
    assert module.EMAIL_BACKEND.endswith("smtp.EmailBackend")
