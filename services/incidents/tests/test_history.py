"""Pruebas del historial de cambios de incidentes (issue #125)."""

import pytest
from django.urls import reverse

from incidents.models import Incident, IncidentHistory

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    from rest_framework.test import APIClient

    return APIClient()


def crear_incidente(api, **extra):
    data = {
        "title": "Correo caído",
        "impact": "alto",
        "urgency": "alta",
        "reported_by": "usr-ana",
    }
    return api.post("/api/incidents/v1/incidents/", {**data, **extra}, format="json")


def test_cambiar_estado_crea_entrada_historial(api):
    response = crear_incidente(api)
    pk = response.json()["id"]

    response = api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {"status": "asignado", "assigned_to": "usr-marta", "changed_by": "usr-marta"},
        format="json",
    )
    assert response.status_code == 200

    entradas = IncidentHistory.objects.filter(incident_id=pk)
    assert entradas.count() >= 1

    estado_cambiado = entradas.filter(field_name="status").first()
    assert estado_cambiado is not None
    assert estado_cambiado.old_value == "nuevo"
    assert estado_cambiado.new_value == "asignado"
    assert estado_cambiado.changed_by == "usr-marta"


def test_cambiar_varios_campos_crea_multiple_entradas(api):
    response = crear_incidente(api)
    pk = response.json()["id"]

    # Primero asignar (transición válida: nuevo -> asignado, requiere agente)
    api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {
            "status": "asignado",
            "urgency": "media",
            "assigned_to": "usr-luis",
            "changed_by": "usr-luis",
        },
        format="json",
    )

    entradas = IncidentHistory.objects.filter(incident_id=pk)
    campos = {e.field_name for e in entradas}
    assert "status" in campos
    assert "urgency" in campos
    assert "assigned_to" in campos

    urgencia = entradas.get(field_name="urgency")
    assert urgencia.old_value == "alta"
    assert urgencia.new_value == "media"


def test_sin_cambios_no_crea_historial(api):
    response = crear_incidente(api)
    pk = response.json()["id"]

    # Enviar los mismos valores que ya tiene
    response = api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "status": "nuevo",
            "changed_by": "usr-sistema",
        },
        format="json",
    )
    assert response.status_code == 200

    entradas = IncidentHistory.objects.filter(incident_id=pk)
    assert entradas.count() == 0


def test_endpoint_historial_devuelve_entradas(api):
    response = crear_incidente(api)
    pk = response.json()["id"]

    api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {"status": "asignado", "assigned_to": "usr-marta", "changed_by": "usr-marta"},
        format="json",
    )

    url = reverse("incident-history", kwargs={"pk": pk})
    response = api.get(url)
    assert response.status_code == 200

    body = response.json()
    assert len(body) >= 1
    campos = {e["field_name"] for e in body}
    assert "status" in campos
    assert "assigned_to" in campos
    estado = next(e for e in body if e["field_name"] == "status")
    assert estado["changed_by"] == "usr-marta"


def test_historial_ordenado_por_fecha_descendente(api):
    response = crear_incidente(api)
    pk = response.json()["id"]

    api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {
            "status": "asignado",
            "assigned_to": "usr-marta",
            "changed_by": "usr-marta",
        },
        format="json",
    )
    api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {"status": "en_proceso", "changed_by": "usr-luis"},
        format="json",
    )

    url = reverse("incident-history", kwargs={"pk": pk})
    response = api.get(url)
    assert response.status_code == 200

    body = response.json()
    assert len(body) >= 2
    # La primera entrada debe ser la más reciente (en_proceso)
    assert body[0]["field_name"] == "status"
    assert body[0]["new_value"] == "en_proceso"


# --- Pruebas específicas para changed_by en creación y actualización ---


def test_crear_sin_changed_by_devuelve_201(api):
    """Crear un incidente sin changed_by debe devolver HTTP 201."""
    response = api.post(
        "/api/incidents/v1/incidents/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "reported_by": "usr-ana",
        },
        format="json",
    )
    assert response.status_code == 201
    body = response.json()
    assert body["priority"] == "P1"
    assert body["status"] == "nuevo"
    assert body["code"].startswith("INC-")


def test_crear_con_changed_by_no_provoca_500(api):
    """Enviar changed_by en POST no debe provocar HTTP 500 ni guardar ese campo en el modelo."""
    response = api.post(
        "/api/incidents/v1/incidents/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "reported_by": "usr-ana",
            "changed_by": "usr-ana",
        },
        format="json",
    )
    assert response.status_code == 201, response.json()
    # Verificar que el incidente se creó correctamente
    incident = Incident.objects.get(pk=response.json()["id"])
    assert incident.title == "Correo caído"
    # No debe haber entradas de historial por la creación
    assert IncidentHistory.objects.filter(incident=incident).count() == 0


def test_patch_con_changed_by_registra_usuario(api):
    """PATCH con changed_by debe registrar correctamente el usuario en IncidentHistory."""
    response = api.post(
        "/api/incidents/v1/incidents/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "reported_by": "usr-ana",
        },
        format="json",
    )
    pk = response.json()["id"]

    response = api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {"status": "asignado", "assigned_to": "usr-marta", "changed_by": "usr-marta"},
        format="json",
    )
    assert response.status_code == 200

    entradas = IncidentHistory.objects.filter(incident_id=pk)
    estado = next(e for e in entradas if e.field_name == "status")
    assert estado.changed_by == "usr-marta"


def test_patch_sin_changed_by_usa_valor_predeterminado(api):
    """PATCH sin changed_by debe registrar 'sistema' como valor predeterminado."""
    response = api.post(
        "/api/incidents/v1/incidents/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "reported_by": "usr-ana",
        },
        format="json",
    )
    pk = response.json()["id"]

    response = api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {"status": "asignado", "assigned_to": "usr-marta"},
        format="json",
    )
    assert response.status_code == 200

    entradas = IncidentHistory.objects.filter(incident_id=pk)
    estado = next(e for e in entradas if e.field_name == "status")
    assert estado.changed_by == "sistema"


def test_patch_varios_campos_genera_entradas_correspondientes(api):
    """Actualizar varios campos genera las entradas correspondientes en el historial."""
    response = api.post(
        "/api/incidents/v1/incidents/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "reported_by": "usr-ana",
        },
        format="json",
    )
    pk = response.json()["id"]

    api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {
            "status": "asignado",
            "urgency": "media",
            "assigned_to": "usr-luis",
            "changed_by": "usr-luis",
        },
        format="json",
    )

    entradas = IncidentHistory.objects.filter(incident_id=pk)
    campos = {e.field_name for e in entradas}
    assert "status" in campos
    assert "urgency" in campos
    assert "assigned_to" in campos

    urgencia = entradas.get(field_name="urgency")
    assert urgencia.old_value == "alta"
    assert urgencia.new_value == "media"
    assert urgencia.changed_by == "usr-luis"


def test_patch_sin_cambios_no_genera_entradas_innecesarias(api):
    """Una actualización sin cambios no genera entradas innecesarias en el historial."""
    response = api.post(
        "/api/incidents/v1/incidents/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "reported_by": "usr-ana",
        },
        format="json",
    )
    pk = response.json()["id"]

    response = api.patch(
        f"/api/incidents/v1/incidents/{pk}/",
        {
            "title": "Correo caído",
            "impact": "alto",
            "urgency": "alta",
            "status": "nuevo",
            "changed_by": "usr-sistema",
        },
        format="json",
    )
    assert response.status_code == 200

    entradas = IncidentHistory.objects.filter(incident_id=pk)
    assert entradas.count() == 0
