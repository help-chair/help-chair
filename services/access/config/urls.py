from django.conf import settings
from django.contrib import admin
from django.http import Http404
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core.activation import BootstrapAdminView


def swagger_ui_view(request, *args, **kwargs):
    if not settings.DEBUG:
        raise Http404
    return SpectacularSwaggerView.as_view(url_name="schema")(request, *args, **kwargs)


urlpatterns = [
    path("health/", include("core.urls")),
    path("api/access/v1/", include("core.auth_urls")),
    # No se expone en el ingress: solo lo alcanza el aprovisionador.
    path(
        "internal/v1/bootstrap-admin",
        BootstrapAdminView.as_view(),
        name="interno-bootstrap-admin",
    ),
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", swagger_ui_view, name="docs"),
]
