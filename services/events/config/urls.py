from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("health/", include("core.urls")),
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/events/v1/schema/", SpectacularAPIView.as_view(), name="events-schema"),
    path(
        "api/events/v1/docs/",
        SpectacularSwaggerView.as_view(url_name="events-schema"),
        name="events-docs",
    ),
    path("api/events/v1/", include("events.urls")),
    path("api/v1/", include(("events.urls", "events"), namespace="events-direct")),
]

handler400 = "config.errors.bad_request"
handler404 = "config.errors.page_not_found"
handler500 = "config.errors.server_error"
