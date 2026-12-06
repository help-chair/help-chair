"""Pruebas de aceptación del módulo de Peticiones (#20).

Comprueban, con los tokens que emite Accesos (`sub` UUID, `rol` y `permisos`), que una petición:
1. se **registra** correctamente,
2. se puede **consultar** (quien la pidió y soporte; nadie más), y
3. permite **dar seguimiento** a su estado de principio a fin.
"""

import pytest
from django.test import override_settings

from peticiones.models import CatalogItem, ServiceRequest
from tests.test_integracion_fase3 import _build_access_jwt

API = "/api/requests/v1/peticiones"
SOLICITANTE = "3f2a9c4e-8d1b-4b5a-9e2f-1c7d6a5b4e3f"
OTRA_PERSONA = "9b1d2c3e-4f5a-4b6c-8d7e-0f1a2b3c4d5e"
AGENTE = "5e6f7a8b-9c0d-4e1f-a2b3-c4d5e6f7a8b9"
ADMIN = "0a1b2c3d-4e5f-4a6b-8c7d-e8f9a0b1c2d3"

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("jwt_activo")]


@pytest.fixture
def jwt_activo():
    with override_settings(JWT_AUTH_ENABLED=True):
        yield


@pytest.fixture
def servicio():
    return CatalogItem.objects.create(name="Periféricos")


def como(user_id: str, rol: str) -> dict:
    return {"HTTP_AUTHORIZATION": f"Bearer {_build_access_jwt(user_id=user_id, role=rol)}"}


def post(client, url: str, datos: dict, quien: dict):
    return client.post(url, datos, content_type="application/json", **quien)


def estado_visto_por(client, peticion_id: str, quien: dict) -> str:
    respuesta = client.get(f"{API}/{peticion_id}/", **quien)
    assert respuesta.status_code == 200
    return respuesta.json()["estado"]


def registrar(client, servicio, **extra) -> dict:
    respuesta = post(
        client,
        f"{API}/",
        {
            "servicio": servicio.id,
            "titulo": "Monitor nuevo",
            "descripcion": "Mi monitor parpadea.",
            "solicitante_id": SOLICITANTE,
            **extra,
        },
        como(SOLICITANTE, "usuario_final"),
    )
    assert respuesta.status_code == 201, respuesta.json()
    return respuesta.json()


def test_la_peticion_se_registra_correctamente(client, servicio):
    creada = registrar(client, servicio)

    assert creada["estado"] == "nuevo"
    assert creada["estado_aprobacion"] == "no_requerida"
    assert creada["solicitante_id"] == SOLICITANTE
    assert creada["asignado_a_id"] == ""
    assert creada["encuesta"] is None
    guardada = ServiceRequest.objects.get(pk=creada["id"])
    assert guardada.title == "Monitor nuevo"
    assert guardada.service == servicio


def test_el_registro_valida_los_datos(client, servicio):
    servicio_inactivo = CatalogItem.objects.create(name="Fax", is_active=False)
    quien = como(SOLICITANTE, "usuario_final")

    sin_titulo = post(client, f"{API}/", {"servicio": servicio.id, "solicitante_id": "x"}, quien)
    inactivo = post(
        client,
        f"{API}/",
        {"servicio": servicio_inactivo.id, "titulo": "Fax", "solicitante_id": SOLICITANTE},
        quien,
    )

    assert sin_titulo.status_code == 400
    assert "titulo" in sin_titulo.json()
    assert inactivo.status_code == 400
    assert ServiceRequest.objects.count() == 0


def test_la_peticion_se_consulta_por_quien_la_pidio_y_por_soporte(client, servicio):
    creada = registrar(client, servicio)
    del_solicitante = client.get(f"{API}/", **como(SOLICITANTE, "usuario_final")).json()
    de_soporte = client.get(f"{API}/?estado=nuevo", **como(AGENTE, "agente_n1")).json()
    de_otra_persona = client.get(f"{API}/", **como(OTRA_PERSONA, "usuario_final")).json()
    detalle_ajeno = client.get(f"{API}/{creada['id']}/", **como(OTRA_PERSONA, "usuario_final"))

    assert [p["id"] for p in del_solicitante] == [creada["id"]]
    assert [p["id"] for p in de_soporte] == [creada["id"]]
    assert de_otra_persona == []
    assert detalle_ajeno.status_code == 404
    sin_token = client.get(f"{API}/{creada['id']}/")
    assert sin_token.status_code == 401


def test_seguimiento_completo_hasta_cerrarla_con_la_encuesta(client, servicio):
    """nuevo → asignado → en_proceso → resuelto → (encuesta) → cerrado, visto por quien la pidió."""
    peticion = registrar(client, servicio)["id"]
    solicitante = como(SOLICITANTE, "usuario_final")
    agente = como(AGENTE, "agente_n1")
    historial = [estado_visto_por(client, peticion, solicitante)]

    asignada = post(client, f"{API}/{peticion}/asignar/", {"asignado_a_id": AGENTE}, agente)
    assert asignada.status_code == 200, asignada.json()
    historial.append(estado_visto_por(client, peticion, solicitante))
    for siguiente in ("en_proceso", "resuelto"):
        cambio = post(client, f"{API}/{peticion}/cambiar-estado/", {"estado": siguiente}, agente)
        assert cambio.status_code == 200, cambio.json()
        historial.append(estado_visto_por(client, peticion, solicitante))

    encuesta = post(
        client,
        f"{API}/{peticion}/encuesta/",
        {"calificacion": 5, "comentario": "Llegó el mismo día."},
        solicitante,
    )
    assert encuesta.status_code == 201
    historial.append(estado_visto_por(client, peticion, solicitante))

    assert historial == ["nuevo", "asignado", "en_proceso", "resuelto", "cerrado"]
    final = client.get(f"{API}/{peticion}/", **solicitante).json()
    assert final["asignado_a_id"] == AGENTE
    assert final["cerrada_en"] is not None
    assert final["encuesta"]["calificacion"] == 5


def test_seguimiento_de_una_peticion_reabierta(client, servicio):
    peticion = registrar(client, servicio)["id"]
    agente = como(AGENTE, "agente_n2")
    solicitante = como(SOLICITANTE, "usuario_final")
    post(client, f"{API}/{peticion}/asignar/", {"asignado_a_id": AGENTE}, agente)
    for siguiente in ("en_proceso", "resuelto"):
        post(client, f"{API}/{peticion}/cambiar-estado/", {"estado": siguiente}, agente)

    reabierta = post(
        client, f"{API}/{peticion}/cambiar-estado/", {"estado": "reabierto"}, solicitante
    )
    assert reabierta.status_code == 200
    assert estado_visto_por(client, peticion, solicitante) == "reabierto"

    retomada = post(client, f"{API}/{peticion}/cambiar-estado/", {"estado": "en_proceso"}, agente)
    assert retomada.status_code == 200
    assert estado_visto_por(client, peticion, solicitante) == "en_proceso"


def test_seguimiento_de_una_peticion_cancelada_con_su_motivo(client, servicio):
    peticion = registrar(client, servicio)["id"]
    solicitante = como(SOLICITANTE, "usuario_final")

    sin_motivo = post(
        client, f"{API}/{peticion}/cambiar-estado/", {"estado": "cancelado"}, solicitante
    )
    cancelada = post(
        client,
        f"{API}/{peticion}/cambiar-estado/",
        {"estado": "cancelado", "motivo_cancelacion": "La registré por error"},
        solicitante,
    )
    despues = post(
        client,
        f"{API}/{peticion}/cambiar-estado/",
        {"estado": "asignado"},
        como(AGENTE, "agente_n1"),
    )

    assert sin_motivo.status_code == 400
    assert cancelada.status_code == 200
    assert cancelada.json()["motivo_cancelacion"] == "La registré por error"
    assert despues.status_code == 400  # una petición cancelada ya no avanza


def test_seguimiento_de_un_cambio_que_requiere_aprobacion(client, servicio):
    """Solicitud de cambio: no avanza hasta que el administrador la aprueba."""
    peticion = registrar(client, servicio, tipo="cambio")["id"]
    agente = como(AGENTE, "agente_n1")
    solicitante = como(SOLICITANTE, "usuario_final")
    post(client, f"{API}/{peticion}/asignar/", {"asignado_a_id": AGENTE}, agente)

    sin_aprobar = post(
        client, f"{API}/{peticion}/cambiar-estado/", {"estado": "en_proceso"}, agente
    )
    assert sin_aprobar.status_code == 400
    assert (
        client.get(f"{API}/{peticion}/", **solicitante).json()["estado_aprobacion"] == "pendiente"
    )

    aprobada = post(
        client, f"{API}/{peticion}/aprobar/", {"aprobador_id": ADMIN}, como(ADMIN, "administrador")
    )
    assert aprobada.status_code == 200
    en_proceso = post(client, f"{API}/{peticion}/cambiar-estado/", {"estado": "en_proceso"}, agente)
    assert en_proceso.status_code == 200
    vista = client.get(f"{API}/{peticion}/", **solicitante).json()
    assert (vista["estado"], vista["estado_aprobacion"]) == ("en_proceso", "aprobado")


def test_las_transiciones_invalidas_no_cambian_el_estado(client, servicio):
    peticion = registrar(client, servicio)["id"]
    agente = como(AGENTE, "agente_n1")

    salto = post(client, f"{API}/{peticion}/cambiar-estado/", {"estado": "resuelto"}, agente)
    encuesta_antes_de_tiempo = post(
        client,
        f"{API}/{peticion}/encuesta/",
        {"calificacion": 4},
        como(SOLICITANTE, "usuario_final"),
    )

    assert salto.status_code == 400
    assert encuesta_antes_de_tiempo.status_code == 400
    assert estado_visto_por(client, peticion, agente) == "nuevo"
