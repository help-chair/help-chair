from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("health/", include("core.urls")),
    path("admin/", admin.site.urls),
    path("api/incidents/v1/", include("incidents.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]

# Errores fuera de DRF también en JSON {codigo, detalle} (incidents/errors.py).
handler404 = "incidents.errors.json_404"
handler500 = "incidents.errors.json_500"
