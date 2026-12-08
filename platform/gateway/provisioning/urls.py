from django.urls import path

from .views import provisioning_notification_view

urlpatterns = [
    path(
        "api/internal/v1/provisioning/notifications",
        provisioning_notification_view,
        name="gateway-provisioning-notifications",
    ),
]
