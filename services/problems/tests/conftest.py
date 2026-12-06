from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient


@pytest.fixture
def api(monkeypatch, settings):
    """Política SINTÉTICA solo para probar negocio; no es una matriz acordada."""
    from core.permissions import OPERATION_PERMISSIONS, OperationPermission
    from problems.views import KnownErrorViewSet, ProblemViewSet

    class BusinessTestPolicy(OperationPermission):
        def has_permission(self, request, view):
            if getattr(view, "action", None) in {None, "metadata"}:
                return True  # Solo permite verificar el 405/OPTIONS de negocio.
            return super().has_permission(request, view)

        def has_object_permission(self, request, view, obj):
            return True

    for operation in OPERATION_PERMISSIONS:
        monkeypatch.setitem(OPERATION_PERMISSIONS, operation, frozenset({"tickets:ver"}))
    monkeypatch.setattr(ProblemViewSet, "permission_classes", [BusinessTestPolicy])
    monkeypatch.setattr(KnownErrorViewSet, "permission_classes", [BusinessTestPolicy])
    settings.ACCESS_IDENTITY = {"company": "synthetic-business-test"}
    client = APIClient()
    client.force_authenticate(
        user=SimpleNamespace(
            is_authenticated=True,
            company="synthetic-business-test",
            permissions=frozenset({"tickets:ver"}),
        ),
        token={"policy": "synthetic-business-test"},
    )
    return client
