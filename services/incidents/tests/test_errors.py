"""Forma única de los errores: {codigo, detalle, campos?} (#508)."""

from unittest.mock import patch

import pytest
from django.db import IntegrityError
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
URL = "/api/incidents/v1/incidents/"


@pytest.fixture
def api():
    return APIClient(raise_request_exception=False)


def forma(body):
    assert set(body) <= {"codigo", "detalle", "campos"}
    assert isinstance(body["codigo"], str) and body["codigo"]
    assert isinstance(body["detalle"], str) and body["detalle"]


def test_validacion_400_con_un_mensaje_por_campo(api):
    response = api.post(URL, {"title": "", "impact": "enorme"}, format="json")
    assert response.status_code == 400
    body = response.json()
    forma(body)
    assert body["codigo"] == "datos_invalidos"
    assert body["detalle"] == "Revisa los campos marcados."
    assert {"title", "impact", "urgency"} <= set(body["campos"])
    assert all(isinstance(message, str) for message in body["campos"].values())


def test_json_mal_formado(api):
    response = api.generic("POST", URL, "{no es json", content_type="application/json")
    assert response.status_code == 400
    assert response.json() == {
        "codigo": "json_invalido",
        "detalle": "El cuerpo de la petición no es JSON válido.",
    }


def test_solo_acepta_json(api):
    response = api.post(URL, {"title": "x"})  # multipart
    assert response.status_code == 415
    assert response.json()["codigo"] == "tipo_no_soportado"


def test_metodo_no_permitido(api):
    response = api.delete(URL)
    assert response.status_code == 405
    assert response.json()["codigo"] == "metodo_no_permitido"
    assert "DELETE" not in response.json()["detalle"]


def test_404_de_la_api(api):
    response = api.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.json() == {"codigo": "no_encontrado", "detalle": "No se encontró el incidente."}


def test_404_fuera_de_la_api_tambien_es_json(api, settings):
    settings.DEBUG = False
    response = api.get("/no-existe/")
    assert response.status_code == 404
    assert response["Content-Type"] == "application/json"
    assert response.json()["codigo"] == "no_encontrado"


def test_error_no_previsto_500_sin_detalles_internos(api):
    with patch("incidents.views.IncidentViewSet.list", side_effect=RuntimeError("clave=secreta")):
        response = api.get(URL)
    assert response.status_code == 500
    body = response.json()
    assert body["codigo"] == "error_interno"
    assert "secreta" not in response.content.decode()
    assert "Traceback" not in response.content.decode()


def test_integridad_responde_409(api):
    with patch("incidents.views.IncidentViewSet.list", side_effect=IntegrityError("duplicado")):
        response = api.get(URL)
    assert response.status_code == 409
    assert response.json()["codigo"] == "conflicto"
    assert "duplicado" not in response.json()["detalle"]


def test_handlers_json_de_django():
    from incidents.errors import json_404, json_500

    assert json_404(None).status_code == 404
    assert json_500(None).status_code == 500
