from django.urls import path

from .views import health_live, health_ready, provisioning_notification_view

urlpatterns = [
    path("health/live", health_live, name="gateway-health-live"),
    path("health/ready", health_ready, name="gateway-health-ready"),
    path(
        "api/internal/v1/provisioning/notifications",
        provisioning_notification_view,
        name="gateway-provisioning-notifications",
    ),
]
