"""Pruebas de cabeceras HTTP de seguridad y superficies deshabilitadas sin DEBUG."""

import pytest


@pytest.mark.django_db
def test_respuestas_incluyen_cabeceras_de_seguridad(client):
    respuesta = client.get("/health/live")
    assert respuesta.status_code == 200
    assert "default-src 'none'" in respuesta["Content-Security-Policy"]
    assert "camera=()" in respuesta["Permissions-Policy"]
    assert respuesta["Cross-Origin-Embedder-Policy"] == "require-corp"
    assert respuesta["Cross-Origin-Opener-Policy"] == "same-origin"
    assert respuesta["Cross-Origin-Resource-Policy"] == "same-origin"
    assert respuesta["X-Content-Type-Options"] == "nosniff"
    assert respuesta["X-Frame-Options"] == "DENY"
    assert respuesta["Cache-Control"] == "no-store"


def test_swagger_ui_no_se_expone_sin_debug(client):
    respuesta = client.get("/api/docs/")
    assert respuesta.status_code == 404
