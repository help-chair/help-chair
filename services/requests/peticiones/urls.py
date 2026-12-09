from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import CatalogItemViewSet, ChangeApproverConfigView, ServiceRequestViewSet

router = DefaultRouter()
router.register("servicios", CatalogItemViewSet, basename="servicios")
router.register("peticiones", ServiceRequestViewSet, basename="peticiones")

urlpatterns = [
    path(
        "configuracion-aprobador/",
        ChangeApproverConfigView.as_view(),
        name="change-approver-config",
    ),
    path("", include(router.urls)),
]
