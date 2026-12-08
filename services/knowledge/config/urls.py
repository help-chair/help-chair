from django.conf import settings
from django.contrib import admin
from django.http import Http404
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def swagger_ui_view(request, *args, **kwargs):
    # Swagger UI carga scripts de un CDN: solo se sirve en desarrollo (#268, igual que access).
    if not settings.DEBUG:
        raise Http404
    return SpectacularSwaggerView.as_view(url_name="schema")(request, *args, **kwargs)


urlpatterns = [
    path("health/", include("core.urls")),
    path("admin/", admin.site.urls),
    path("api/knowledge/v1/", include("articles.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", swagger_ui_view, name="docs"),
]
