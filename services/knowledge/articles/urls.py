from django.urls import path
from rest_framework.routers import SimpleRouter

from articles.feedback_api import FeedbackView
from articles.metrics_api import MetricsArticlesView, MetricsSummaryView
from articles.search_api import SearchArticleViewSet, SolutionsView
from articles.usage_api import UsageView

router = SimpleRouter()
# "articulos" es la ruta del contrato; el basename solo nombra las URL internamente.
router.register("articulos", SearchArticleViewSet, basename="article")

# Una sola lista: una segunda asignación de urlpatterns descartaría las rutas anteriores.
urlpatterns = [
    path("soluciones/", SolutionsView.as_view(), name="solutions"),
    # /metricas/ y no /articulos/metricas/: el router captura /articulos/{id}/ (#266).
    path("metricas/resumen/", MetricsSummaryView.as_view(), name="metrics-summary"),
    path("metricas/articulos/", MetricsArticlesView.as_view(), name="metrics-articles"),
    path("articulos/<str:id>/usos/", UsageView.as_view(), name="article-usage"),
    path(
        "articulos/<str:id>/usos/<str:interaccion_id>/valoracion/",
        FeedbackView.as_view(),
        name="article-feedback",
    ),
    *router.urls,
]
