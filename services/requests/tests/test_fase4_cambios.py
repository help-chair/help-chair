import pytest
from rest_framework.test import APIClient

from peticiones.models import CatalogItem, ServiceRequest


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def catalogo_activo(db):
    return CatalogItem.objects.create(
        name="Despliegue en producción",
        description="Cambio estándar de despliegue",
        is_active=True,
    )


@pytest.mark.django_db
def test_configurar_aprobador_onboarding_y_heredarlo_en_cambio(api_client, catalogo_activo):
    resp_put = api_client.put(
        "/api/requests/v1/configuracion-aprobador/",
        {"aprobador_por_defecto_id": "user-approver-onboarding-1"},
        format="json",
    )
    assert resp_put.status_code == 200
    assert resp_put.data["aprobador_por_defecto_id"] == "user-approver-onboarding-1"

    resp_get = api_client.get("/api/requests/v1/configuracion-aprobador/")
    assert resp_get.status_code == 200
    assert resp_get.data["aprobador_por_defecto_id"] == "user-approver-onboarding-1"

    resp_create = api_client.post(
        "/api/requests/v1/peticiones/",
        {
            "tipo": "cambio",
            "servicio": catalogo_activo.id,
            "titulo": "Actualizar versión de base de datos",
            "solicitante_id": "user-requester-1",
        },
        format="json",
    )
    assert resp_create.status_code == 201
    assert resp_create.data["estado_aprobacion"] == "pendiente"
    assert resp_create.data["aprobador_id"] == "user-approver-onboarding-1"


@pytest.mark.django_db
def test_flujo_cambio_aprobado_a_implementado(api_client, catalogo_activo):
    create_resp = api_client.post(
        "/api/requests/v1/peticiones/",
        {
            "tipo": "cambio",
            "servicio": catalogo_activo.id,
            "titulo": "Cambio de regla de firewall",
            "solicitante_id": "user-requester-1",
            "aprobador_id": "user-approver-99",
        },
        format="json",
    )
    peticion_id = create_resp.data["id"]

    api_client.post(
        f"/api/requests/v1/peticiones/{peticion_id}/asignar/",
        {"asignado_a_id": "user-agent-1"},
        format="json",
    )

    resp_approve = api_client.post(
        f"/api/requests/v1/peticiones/{peticion_id}/aprobar/",
        {"aprobador_id": "user-approver-99"},
        format="json",
    )
    assert resp_approve.status_code == 200
    assert resp_approve.data["estado_aprobacion"] == "aprobado"

    resp_progress = api_client.post(
        f"/api/requests/v1/peticiones/{peticion_id}/cambiar-estado/",
        {"estado": "en_proceso"},
        format="json",
    )
    assert resp_progress.status_code == 200

    resp_impl = api_client.post(f"/api/requests/v1/peticiones/{peticion_id}/implementar/")
    assert resp_impl.status_code == 200
    assert resp_impl.data["estado"] == ServiceRequest.Status.IMPLEMENTED


@pytest.mark.django_db
def test_rechaza_implementar_si_es_servicio_o_no_esta_aprobado(api_client, catalogo_activo):
    srv_resp = api_client.post(
        "/api/requests/v1/peticiones/",
        {
            "tipo": "servicio",
            "servicio": catalogo_activo.id,
            "titulo": "Acceso a VPN",
            "solicitante_id": "user-requester-1",
        },
        format="json",
    )
    srv_id = srv_resp.data["id"]

    resp_srv_impl = api_client.post(f"/api/requests/v1/peticiones/{srv_id}/implementar/")
    assert resp_srv_impl.status_code == 400
