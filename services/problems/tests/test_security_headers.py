"""Cabeceras HTTP de seguridad y Swagger UI deshabilitado sin DEBUG (#268, igual que access)."""

import pytest


@pytest.mark.django_db
@pytest.mark.parametrize("ruta", ["/health/live", "/health/ready", "/ruta-que-no-existe/"])
def test_respuestas_incluyen_cabeceras_de_seguridad(client, ruta):
    respuesta = client.get(ruta)
    assert "default-src 'none'" in respuesta["Content-Security-Policy"]
    assert "camera=()" in respuesta["Permissions-Policy"]
    assert respuesta["Cross-Origin-Embedder-Policy"] == "require-corp"
    assert respuesta["Cross-Origin-Opener-Policy"] == "same-origin"
    assert respuesta["Cross-Origin-Resource-Policy"] == "same-origin"
    assert respuesta["X-Content-Type-Options"] == "nosniff"
    assert respuesta["X-Frame-Options"] == "DENY"
    assert respuesta["Cache-Control"] == "no-store"


def test_swagger_ui_no_se_expone_sin_debug(client):
    assert client.get("/api/docs/").status_code == 404


def test_el_esquema_sigue_disponible_para_validar_el_contrato(client):
    assert client.get("/api/schema/").status_code == 200
