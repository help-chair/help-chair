from django.urls import path
from rest_framework.routers import SimpleRouter

from articles.usage_api import UsageView
from articles.views import ArticleViewSet
from articles.search_api import SearchArticleViewSet, SolutionsView

router = SimpleRouter()
# "articulos" es la ruta del contrato; el basename solo nombra las URL internamente.
router.register("articulos", SearchArticleViewSet, basename="article")

urlpatterns = [
    path("articulos/<str:id>/usos/", UsageView.as_view(), name="article-usage")
] + router.urls
urlpatterns = [path("soluciones/", SolutionsView.as_view(), name="solutions")] + router.urls
