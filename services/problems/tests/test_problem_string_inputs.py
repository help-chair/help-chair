"""Los tipos string declarados no se convierten desde números u otros valores."""

import pytest

from problems.models import Problem
from tests.factories import ProblemFactory

pytestmark = pytest.mark.django_db
URL = "/api/problems/v1/problemas/"
CREATE_FIELDS = ["titulo", "descripcion", "prioridad", "origen", "causa_raiz", "asignado_a_id"]
UPDATE_FIELDS = [name for name in CREATE_FIELDS if name != "origen"]


@pytest.mark.parametrize("field", CREATE_FIELDS)
@pytest.mark.parametrize("value", [3, True, None, [], {}])
def test_create_known_string_field_rejects_other_json_types(api, field, value):
    body = {"titulo": "Título", "descripcion": "Descripción", field: value}
    response = api.post(URL, body, format="json")
    assert response.status_code == 400 and field in response.json()["campos"]
    assert not Problem.objects.exists()


@pytest.mark.parametrize("field", UPDATE_FIELDS)
@pytest.mark.parametrize("value", [3, True, None, [], {}])
def test_patch_known_string_field_rejects_other_json_types_atomically(api, field, value):
    problem = ProblemFactory()
    before = Problem.objects.values().get(pk=problem.pk)
    response = api.patch(f"{URL}{problem.pk}/", {field: value}, format="json")
    assert response.status_code == 400 and field in response.json()["campos"]
    assert Problem.objects.values().get(pk=problem.pk) == before


def test_valid_strings_and_empty_optional_strings_keep_spanish_json(api):
    body = {
        "titulo": "Título",
        "descripcion": "Descripción",
        "prioridad": "alta",
        "origen": "manual",
        "causa_raiz": "",
        "asignado_a_id": "",
    }
    response = api.post(URL, body, format="json")
    assert response.status_code == 201
    assert {name: response.json()[name] for name in body} == body
    detail = f"{URL}{response.json()['id']}/"
    response = api.patch(detail, {"causa_raiz": "Causa", "asignado_a_id": "usr-17"}, format="json")
    assert response.status_code == 200
    problem = Problem.objects.get()
    assert (problem.root_cause, problem.assignee_id) == ("Causa", "usr-17")


def test_create_keeps_existing_unknown_field_behavior(api):
    response = api.post(
        URL, {"titulo": "Título", "descripcion": "Descripción", "extra": {"x": 1}}, format="json"
    )
    assert response.status_code == 201 and "extra" not in response.json()
    assert Problem.objects.count() == 1


def test_patch_keeps_existing_unknown_field_rejection(api):
    problem = ProblemFactory()
    response = api.patch(f"{URL}{problem.pk}/", {"extra": "x"}, format="json")
    assert response.status_code == 400 and "extra" in response.json()["campos"]
