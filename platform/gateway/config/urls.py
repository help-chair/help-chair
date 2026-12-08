from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from provisioning.views import provisioning_notification_view

urlpatterns = [
    path("health/", include("core.urls")),
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path(
        "api/internal/v1/provisioning/notifications",
        provisioning_notification_view,
        name="gateway-provisioning-notifications",
    ),
]
