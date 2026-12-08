"""Rendimiento: el número de consultas no crece con los datos (#512).

Comparación antes/después: sin `select_related` el serializador lee la encuesta de cada
incidente con una consulta extra (N+1); el queryset de la vista la trae con un JOIN. El filtro
por empresa usa el índice (company_id, status, priority) y la paginación se mantiene.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from incidents.models import Escalation, Incident, SatisfactionSurvey, Status

pytestmark = pytest.mark.django_db
URL = "/api/incidents/v1/incidents/"
ESCALATIONS = "/api/incidents/v1/escalations/"


def poblar(n):
    for i in range(n):
        incident = Incident.objects.create(
            title=f"Falla {i}", impact="medio", urgency="media", reported_by="usr-ana"
        )
        incident.assigned_to = "usr-marta"
        incident.save()
        Escalation.objects.create(incident=incident, level=2, reason="x", escalated_by="usr-marta")
        if i % 2:
            Incident.objects.filter(pk=incident.pk).update(status=Status.RESOLVED)
            SatisfactionSurvey.objects.create(incident=incident, rating=5, submitted_by="usr-ana")
    return incident


def consultas(path):
    api = APIClient()
    with CaptureQueriesContext(connection) as ctx:
        response = api.get(path)
    assert response.status_code == 200
    return len(ctx.captured_queries)


@pytest.mark.parametrize("path", [URL, ESCALATIONS, f"{URL}?status=resuelto"])
def test_los_listados_no_crecen_con_los_datos(path):
    poblar(2)  # uno abierto y uno resuelto con encuesta
    con_uno = consultas(path)
    poblar(18)
    assert consultas(path) == con_uno
    assert con_uno <= 3  # conteo de la página + página (+ encuesta/incidente vía JOIN)


def test_historial_no_crece_con_los_cambios():
    incident = poblar(1)
    con_pocos = consultas(f"{URL}{incident.pk}/history/")
    for i in range(20):
        incident.title = f"Cambio {i}"
        incident.save()
    assert consultas(f"{URL}{incident.pk}/history/") == con_pocos


def test_antes_y_despues_de_select_related():
    from incidents.serializers import IncidentSerializer

    poblar(10)

    def costo(queryset):
        with CaptureQueriesContext(connection) as ctx:
            IncidentSerializer(list(queryset), many=True).data  # noqa: B018
        return len(ctx.captured_queries)

    antes = costo(Incident.objects.all())
    despues = costo(Incident.objects.select_related("survey"))
    assert antes >= 10 + 1
    assert despues == 1


def test_el_listado_sigue_paginado():
    poblar(3)
    body = APIClient().get(URL, {"page_size": 1}).json()
    assert {"count", "next", "previous", "results"} <= set(body)
