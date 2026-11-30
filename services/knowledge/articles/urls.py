from django.urls import path
from rest_framework.routers import SimpleRouter

from articles.search_api import SearchArticleViewSet, SolutionsView
from articles.usage_api import UsageView

router = SimpleRouter()
# "articulos" es la ruta del contrato; el basename solo nombra las URL internamente.
router.register("articulos", SearchArticleViewSet, basename="article")

urlpatterns = [
    path("articulos/<str:id>/usos/", UsageView.as_view(), name="article-usage"),
    path("soluciones/", SolutionsView.as_view(), name="solutions"),
] + router.urls
