"""#268 — aislamiento entre empresas y matriz #255 en Problems, con JWT RS256 real.

Complementa test_authorization_policy y test_authentication_integration; los casos ya
cubiertos allí no se repiten (ver docs/reports/problems-knowledge-aislamiento.md).
"""

import time
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from rest_framework.test import APIClient

from problems.models import KnownError, Problem, ProblemIncident
from tests.conftest import ROLE_PERMISSIONS
from tests.factories import KnownErrorFactory, ProblemFactory, ProblemIncidentFactory

pytestmark = pytest.mark.django_db
STACK = "test"  # Empresa del stack en la fixture signed_client.
BASE = "/api/problems/v1/problemas/"
KNOWN = "/api/problems/v1/errores-conocidos/"
ROUTES = [
    "listar",
    "crear",
    "detalle",
    "editar",
    "estado",
    "incidentes",
    "vincular",
    "desvincular",
    "errores_listar",
    "errores_crear",
    "errores_detalle",
    "errores_editar",
]
ID_ROUTES = [
    "detalle",
    "editar",
    "estado",
    "incidentes",
    "vincular",
    "desvincular",
    "errores_detalle",
    "errores_editar",
]
BODY_ROUTES = ["crear", "editar", "estado", "vincular", "errores_crear", "errores_editar"]


def route(name, problem_id, known_id, incident_id="INC-1"):
    problem = f"{BASE}{problem_id}/"
    return {
        "listar": ("get", BASE, None),
        "crear": ("post", BASE, {"titulo": "Intento", "descripcion": "D"}),
        "detalle": ("get", problem, None),
        "editar": ("patch", problem, {"titulo": "Intento"}),
        "estado": ("post", f"{problem}estado/", {"estado": "en_analisis"}),
        "incidentes": ("get", f"{problem}incidentes/", None),
        "vincular": ("post", f"{problem}incidentes/", {"incidente_id": "INC-NUEVO"}),
        "desvincular": ("delete", f"{problem}incidentes/{incident_id}/", None),
        "errores_listar": ("get", KNOWN, None),
        "errores_crear": (
            "post",
            KNOWN,
            {
                "problema_id": problem_id,
                "titulo": "E",
                "descripcion": "D",
                "causa_raiz": "C",
                "workaround": "W",
            },
        ),
        "errores_detalle": ("get", f"{KNOWN}{known_id}/", None),
        "errores_editar": ("patch", f"{KNOWN}{known_id}/", {"workaround": "Intento"}),
    }[name]


def call(client, method, path, body, **headers):
    if body is None:
        return getattr(client, method)(path, **headers)
    return getattr(client, method)(path, body, format="json", **headers)


def snapshot():
    return (
        list(Problem.objects.order_by("pk").values()),
        list(ProblemIncident.objects.order_by("pk").values()),
        list(KnownError.objects.order_by("pk").values()),
    )


def assert_unauthenticated(response):
    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Bearer"
    assert response.json()["codigo"] == "no_autenticado"


@pytest.fixture
def foreign(signed_client, private_key):
    """Mismo mecanismo y clave que signed_client; solo cambia la empresa firmada."""

    def client(role="administrador"):
        now = int(time.time())
        claims = dict(
            sub=str(uuid4()),
            empresa="otra-empresa",
            iss="access-test",
            iat=now - 1,
            exp=now + 300,
            rol=role,
            permisos=ROLE_PERMISSIONS[role],
            token_type="access",
        )
        token = jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "policy-test"})
        result = APIClient()
        result.credentials(HTTP_AUTHORIZATION="Bearer " + token)
        return result

    return client


@pytest.fixture
def stack():
    owner = str(uuid4())
    problem = ProblemFactory(assignee_id=owner)
    ProblemIncidentFactory(problem=problem, incident_id="INC-1")
    known = KnownErrorFactory(problem=problem)
    return SimpleNamespace(problem=problem, known=known, owner=owner)


def stack_route(name, stack):
    return route(name, stack.problem.pk, stack.known.pk)


# --- Aislamiento entre empresas ------------------------------------------------------------------


@pytest.mark.parametrize("name", ROUTES)
def test_foreign_company_is_401_on_every_route_without_mutation(foreign, stack, name):
    before = snapshot()
    assert_unauthenticated(call(foreign(), *stack_route(name, stack)))
    assert snapshot() == before


@pytest.mark.parametrize("name", ID_ROUTES)
def test_foreign_company_response_does_not_reveal_existence(foreign, stack, name):
    existing = call(foreign(), *stack_route(name, stack))
    missing = call(foreign(), *route(name, 999_999, 999_999, "INC-INEXISTENTE"))
    assert_unauthenticated(existing)
    assert (missing.status_code, missing.json(), missing["WWW-Authenticate"]) == (
        existing.status_code,
        existing.json(),
        existing["WWW-Authenticate"],
    )


@pytest.mark.parametrize("name", ROUTES)
@pytest.mark.parametrize("header", [None, "HTTP_X_EMPRESA", "HTTP_X_COMPANY", "HTTP_EMPRESA"])
def test_query_or_header_cannot_select_the_stack_company(foreign, stack, name, header):
    method, path, body = stack_route(name, stack)
    headers = {header: STACK} if header else {}
    if header is None:
        path = f"{path}{'&' if '?' in path else '?'}empresa={STACK}"
    before = snapshot()
    assert_unauthenticated(call(foreign(), method, path, body, **headers))
    assert snapshot() == before


@pytest.mark.parametrize("name", BODY_ROUTES)
def test_body_cannot_select_the_stack_company(foreign, stack, name):
    method, path, body = stack_route(name, stack)
    before = snapshot()
    assert_unauthenticated(call(foreign(), method, path, {**body, "empresa": STACK}))
    assert snapshot() == before


# --- Matriz: usuario_final -----------------------------------------------------------------------


@pytest.mark.parametrize("name", ROUTES)
@pytest.mark.parametrize(
    "permissions", [None, ["tickets:ver", "tickets:atender", "tickets:escalar"]]
)
def test_end_user_is_403_on_every_route_without_mutation(signed_client, stack, name, permissions):
    client = signed_client("usuario_final", permissions=permissions)
    before = snapshot()
    response = call(client, *stack_route(name, stack))
    assert response.status_code == 403
    assert snapshot() == before


@pytest.mark.parametrize("name", ID_ROUTES)
def test_end_user_403_does_not_reveal_existence(signed_client, stack, name):
    client = signed_client("usuario_final")
    existing = call(client, *stack_route(name, stack))
    missing = call(client, *route(name, 999_999, 999_999, "INC-INEXISTENTE"))
    assert existing.status_code == missing.status_code == 403
    assert existing.json() == missing.json()


# --- Matriz: N1 ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [{}, {"causa_raiz": "", "asignado_a_id": ""}, {"estado": "cerrado"}, {"prioridad": "alta"}],
)
def test_n1_creates_only_registered_problems_without_cause_or_assignee(signed_client, extra):
    response = signed_client("agente_n1").post(
        BASE, {"titulo": "Patrón", "descripcion": "Tres incidentes", **extra}, format="json"
    )
    assert response.status_code == 201
    problem = Problem.objects.get()
    assert (problem.status, problem.root_cause, problem.assignee_id) == ("registrado", "", "")


@pytest.mark.parametrize(
    "name", ["editar", "estado", "desvincular", "errores_crear", "errores_editar"]
)
def test_n1_cannot_edit_change_state_unlink_or_write_known_errors(signed_client, stack, name):
    before = snapshot()
    assert call(signed_client("agente_n1"), *stack_route(name, stack)).status_code == 403
    assert snapshot() == before


# --- Matriz: N2 edita solo lo asignado a su sub --------------------------------------------------


@pytest.mark.parametrize(
    "name", ["editar", "estado", "desvincular", "errores_crear", "errores_editar"]
)
def test_n2_writes_only_problems_assigned_to_its_subject(signed_client, stack, name):
    stranger = signed_client("agente_n2")
    before = snapshot()
    assert call(stranger, *stack_route(name, stack)).status_code == 403
    assert snapshot() == before
    owner = signed_client("agente_n2", stack.owner)
    expected = {"editar": 200, "estado": 200, "desvincular": 204, "errores_crear": 201}
    assert call(owner, *stack_route(name, stack)).status_code == expected.get(name, 200)


@pytest.mark.parametrize("target", ["other", ""])
def test_n2_cannot_reassign_or_release_its_own_problem(signed_client, stack, target):
    owner = signed_client("agente_n2", stack.owner)
    value = str(uuid4()) if target == "other" else ""
    before = snapshot()
    response = owner.patch(f"{BASE}{stack.problem.pk}/", {"asignado_a_id": value}, format="json")
    assert response.status_code == 403
    assert snapshot() == before


def test_n2_cannot_take_a_problem_already_assigned_to_someone_else(signed_client, stack):
    n2 = signed_client("agente_n2")
    before = snapshot()
    response = n2.patch(
        f"{BASE}{stack.problem.pk}/", {"asignado_a_id": n2.identity_subject}, format="json"
    )
    assert response.status_code == 403
    assert snapshot() == before


# --- Matriz: reasignar exige empresa:configurar --------------------------------------------------


@pytest.mark.parametrize(
    ("current", "value"), [("assigned", "other"), ("assigned", ""), ("free", "other")]
)
def test_admin_without_company_configure_cannot_assign(signed_client, current, value):
    problem = ProblemFactory(assignee_id=str(uuid4()) if current == "assigned" else "")
    admin = signed_client(
        "administrador", permissions=["tickets:ver", "tickets:atender", "tickets:escalar"]
    )
    new = str(uuid4()) if value == "other" else ""
    before = snapshot()
    for body in ({"asignado_a_id": new}, {"asignado_a_id": new, "titulo": "Con edición"}):
        response = admin.patch(f"{BASE}{problem.pk}/", body, format="json")
        assert response.status_code == 403
    assert snapshot() == before


def test_admin_with_company_configure_reassigns_and_edits_with_both_scopes(signed_client, stack):
    url = f"{BASE}{stack.problem.pk}/"
    configure_only = signed_client("administrador", permissions=["empresa:configurar"])
    first, second = str(uuid4()), str(uuid4())
    assert configure_only.patch(url, {"asignado_a_id": first}, format="json").status_code == 200
    full = signed_client("administrador")
    response = full.patch(url, {"asignado_a_id": second, "titulo": "Reasignado"}, format="json")
    assert response.status_code == 200
    stack.problem.refresh_from_db()
    assert (stack.problem.assignee_id, stack.problem.title) == (second, "Reasignado")
    assert full.patch(url, {"asignado_a_id": ""}, format="json").status_code == 200
    stack.problem.refresh_from_db()
    assert stack.problem.assignee_id == ""
