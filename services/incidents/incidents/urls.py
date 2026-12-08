from rest_framework.routers import DefaultRouter

from .views import EscalationViewSet, IncidentViewSet

router = DefaultRouter(trailing_slash=True)
router.register("incidents", IncidentViewSet, basename="incident")
router.register("escalations", EscalationViewSet, basename="escalation")

urlpatterns = router.urls
