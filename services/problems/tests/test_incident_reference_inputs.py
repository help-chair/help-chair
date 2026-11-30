"""Tipo y preservación literal de referencias externas, por la API existente."""

from urllib.parse import quote

import pytest

from problems.models import ProblemIncident
from tests.factories import ProblemFactory

pytestmark = pytest.mark.django_db


def links_url(problem):
    return f"/api/problems/v1/problemas/{problem.pk}/incidentes/"


@pytest.mark.parametrize("value", [3, True, None, [], {}])
def test_non_string_reference_is_rejected_without_creating_link(api, value):
    problem = ProblemFactory()
    response = api.post(links_url(problem), {"incidente_id": value}, format="json")
    assert response.status_code == 400 and "incidente_id" in response.json()["campos"]
    assert not ProblemIncident.objects.exists()


@pytest.mark.parametrize("reference", [" INC-1", "INC-1 ", " INC-1 ", " ", "INC 1", "INC-á"])
def test_literal_reference_round_trips_through_create_list_and_delete(api, reference):
    problem = ProblemFactory()
    route = links_url(problem)
    response = api.post(route, {"incidente_id": reference}, format="json")
    assert response.status_code == 201 and response.json()["incidente_id"] == reference
    assert ProblemIncident.objects.get().incident_id == reference
    listed = api.get(route)
    assert listed.status_code == 200 and listed.json()[0]["incidente_id"] == reference
    deleted = api.delete(route + quote(reference, safe="") + "/")
    assert deleted.status_code == 204 and not ProblemIncident.objects.exists()


def test_exact_duplicate_is_409_while_whitespace_variants_remain_distinct(api):
    problem = ProblemFactory()
    route = links_url(problem)
    for reference in ["INC-1", " INC-1", "INC-1 "]:
        assert api.post(route, {"incidente_id": reference}, format="json").status_code == 201
    response = api.post(route, {"incidente_id": " INC-1"}, format="json")
    assert response.status_code == 409 and response.json()["codigo"] == "incidente_ya_vinculado"
    assert set(ProblemIncident.objects.values_list("incident_id", flat=True)) == {
        "INC-1",
        " INC-1",
        "INC-1 ",
    }


def test_unknown_properties_keep_existing_ignored_behavior(api):
    problem = ProblemFactory()
    response = api.post(
        links_url(problem), {"incidente_id": "INC-1", "extra": {"x": 1}}, format="json"
    )
    assert response.status_code == 201 and "extra" not in response.json()
    assert ProblemIncident.objects.get().incident_id == "INC-1"
