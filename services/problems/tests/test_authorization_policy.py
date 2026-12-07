"""Matriz #255 a través de DRF/JWT real y transacciones PostgreSQL."""

import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from django.db import connections

from problems.models import Problem, ProblemIncident
from tests.factories import KnownErrorFactory, ProblemFactory

BASE = "/api/problems/v1/problemas/"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "role,expected",
    [("usuario_final", 403), ("agente_n1", 200), ("agente_n2", 200), ("administrador", 200)],
)
def test_read_and_register_follow_real_role_catalog(signed_client, role, expected):
    client = signed_client(role)
    assert client.get(BASE).status_code == expected
    response = client.post(
        BASE, {"titulo": "Patrón observado", "descripcion": "Tres casos"}, format="json"
    )
    assert response.status_code == (403 if role == "usuario_final" else 201)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "extra", [{"causa_raiz": "confirmada"}, {"asignado_a_id": str(uuid4())}, {"origen": "patron"}]
)
def test_n1_cannot_claim_technical_authority_at_creation(signed_client, extra):
    response = signed_client("agente_n1").post(
        BASE, {"titulo": "A", "descripcion": "B", **extra}, format="json"
    )
    assert response.status_code == 403
    assert not Problem.objects.exists()


@pytest.mark.django_db
def test_responsibility_and_administrative_assignment_are_separate(signed_client):
    subject = str(uuid4())
    n2 = signed_client("agente_n2", subject)
    problem = ProblemFactory()
    url = f"{BASE}{problem.pk}/"
    assert n2.patch(url, {"titulo": "No es mío"}, format="json").status_code == 403
    assert (
        n2.patch(
            url, {"asignado_a_id": subject, "titulo": "Toma con edición"}, format="json"
        ).status_code
        == 403
    )
    assert n2.patch(url, {"asignado_a_id": subject}, format="json").status_code == 200
    assert n2.patch(url, {"titulo": "Investigación"}, format="json").status_code == 200
    assert n2.patch(url, {"asignado_a_id": ""}, format="json").status_code == 403
    assert (
        signed_client("agente_n1")
        .post(url + "estado/", {"estado": "en_analisis"}, format="json")
        .status_code
        == 403
    )
    assert n2.post(url + "estado/", {"estado": "en_analisis"}, format="json").status_code == 200
    admin = signed_client("administrador", permissions=["empresa:configurar"])
    assert admin.patch(url, {"asignado_a_id": str(uuid4())}, format="json").status_code == 200
    assert admin.patch(url, {"titulo": "Sin permiso técnico"}, format="json").status_code == 403
    assert n2.patch(url, {"titulo": "Tras reasignación"}, format="json").status_code == 403


@pytest.mark.django_db
def test_known_errors_use_parent_owner_and_n1_only_adds_links(signed_client):
    subject = str(uuid4())
    problem = ProblemFactory(assignee_id=subject)
    error = KnownErrorFactory(problem=problem)
    n2 = signed_client("agente_n2", subject)
    other = signed_client("agente_n2")
    known = f"/api/problems/v1/errores-conocidos/{error.pk}/"
    assert other.patch(known, {"workaround": "Ajeno"}, format="json").status_code == 403
    assert n2.patch(known, {"workaround": "Solución temporal"}, format="json").status_code == 200
    body = {
        "problema_id": problem.pk,
        "titulo": "Error",
        "descripcion": "D",
        "causa_raiz": "C",
        "workaround": "W",
    }
    assert other.post("/api/problems/v1/errores-conocidos/", body, format="json").status_code == 403
    assert n2.post("/api/problems/v1/errores-conocidos/", body, format="json").status_code == 201
    links = f"{BASE}{problem.pk}/incidentes/"
    n1 = signed_client("agente_n1")
    assert n1.post(links, {"incidente_id": "INC-255"}, format="json").status_code == 201
    assert n1.delete(links + "INC-255/").status_code == 403
    assert other.delete(links + "INC-255/").status_code == 403
    assert n2.delete(links + "INC-255/").status_code == 204
    assert not ProblemIncident.objects.exists()


@pytest.mark.django_db
def test_missing_scope_does_not_become_authority_from_role(signed_client):
    for role in ("agente_n1", "agente_n2", "administrador"):
        assert signed_client(role, permissions=[]).get(BASE).status_code == 403
    admin = signed_client("administrador", permissions=["tickets:escalar"])
    response = admin.post(
        BASE, {"titulo": "T", "descripcion": "D", "asignado_a_id": str(uuid4())}, format="json"
    )
    assert response.status_code == 403


@pytest.mark.django_db(transaction=True)
def test_two_n2_cannot_take_the_same_problem(signed_client):
    problem = ProblemFactory()
    barrier = threading.Barrier(2)
    subjects = [str(uuid4()), str(uuid4())]

    def take(subject):
        try:
            client = signed_client("agente_n2", subject)
            barrier.wait(timeout=10)
            response = client.patch(
                f"{BASE}{problem.pk}/", {"asignado_a_id": subject}, format="json"
            )
            return response.status_code, subject
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(take, subjects))
    assert sorted(status for status, _ in results) == [200, 403]
    problem.refresh_from_db()
    assert problem.assignee_id == next(subject for status, subject in results if status == 200)


@pytest.mark.django_db
def test_audit_after_commit_omits_body_and_credentials(
    signed_client, caplog, django_capture_on_commit_callbacks
):
    client = signed_client("agente_n1")
    caplog.set_level("INFO", logger="core.audit")
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            BASE, {"titulo": "private-domain-content", "descripcion": "D"}, format="json"
        )
    assert response.status_code == 201
    assert "authorized_write" in caplog.text and client.identity_subject in caplog.text
    assert "private-domain-content" not in caplog.text and "Bearer" not in caplog.text


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["usuario_final", "agente_n1", "agente_n2", "administrador"])
def test_capabilities_not_role_control_technical_write(signed_client, role):
    subject = str(uuid4())
    problem = ProblemFactory(assignee_id=subject)
    url = f"{BASE}{problem.pk}/"
    for permissions in (["tickets:atender"], ["tickets:resolver"]):
        denied = signed_client(role, subject, permissions=permissions)
        assert denied.patch(url, {"titulo": "Denegado"}, format="json").status_code == 403
    problem.refresh_from_db()
    assert problem.title != "Denegado"
    allowed = signed_client(role, subject, permissions=["tickets:atender", "tickets:resolver"])
    assert allowed.patch(url, {"titulo": "Por capacidad"}, format="json").status_code == 200
    foreign = ProblemFactory()
    assert allowed.patch(f"{BASE}{foreign.pk}/", {"titulo": "Ajeno"}).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize(
    "permissions,expected",
    [
        (["tickets:ver"], 403),
        (["tickets:ver", "usuarios:administrar"], 403),
        (["tickets:ver", "tickets:atender"], 200),
        (["tickets:ver", "tickets:escalar"], 200),
        (["tickets:ver", "tickets:resolver"], 200),
        (["tickets:ver", "empresa:configurar"], 200),
    ],
)
def test_read_requires_support_capability(signed_client, permissions, expected):
    assert signed_client("usuario_final", permissions=permissions).get(BASE).status_code == expected


@pytest.mark.django_db
def test_assignment_and_technical_privileges_remain_separate(signed_client):
    problem = ProblemFactory(assignee_id=str(uuid4()))
    url = f"{BASE}{problem.pk}/"
    actor = signed_client("agente_n1", permissions=["empresa:configurar"])
    assert actor.patch(url, {"asignado_a_id": ""}, format="json").status_code == 200
    assert actor.patch(url, {"titulo": "Solo configuración"}).status_code == 403
    for technical in (["tickets:atender"], ["tickets:resolver"]):
        incomplete = signed_client("administrador", permissions=["empresa:configurar", *technical])
        assert incomplete.patch(url, {"titulo": "Incompleto"}).status_code == 403
    actor = signed_client(
        "usuario_final", permissions=["empresa:configurar", "tickets:atender", "tickets:resolver"]
    )
    assert actor.patch(url, {"titulo": "Capacidades completas"}).status_code == 200


@pytest.mark.django_db
def test_create_permissions_preserve_initial_and_assignment_boundaries(signed_client):
    basic = {"titulo": "T", "descripcion": "D"}
    limited = signed_client("administrador", permissions=["tickets:escalar"])
    for extra in ({"causa_raiz": "C"}, {"asignado_a_id": str(uuid4())}, {"origen": "patron"}):
        assert limited.post(BASE, {**basic, **extra}, format="json").status_code == 403
    assert limited.post(BASE, basic, format="json").status_code == 201
    subject = str(uuid4())
    technical = signed_client(
        "agente_n1", subject, permissions=["tickets:escalar", "tickets:resolver"]
    )
    assert (
        technical.post(BASE, {**basic, "asignado_a_id": subject}, format="json").status_code == 201
    )
    assert (
        technical.post(BASE, {**basic, "asignado_a_id": str(uuid4())}, format="json").status_code
        == 403
    )
    configure = signed_client(
        "usuario_final", permissions=["tickets:escalar", "empresa:configurar"]
    )
    assert (
        configure.post(BASE, {**basic, "asignado_a_id": str(uuid4())}, format="json").status_code
        == 201
    )
