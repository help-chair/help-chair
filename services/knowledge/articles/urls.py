from django.urls import path
from rest_framework.routers import SimpleRouter

from articles.search_api import SearchArticleViewSet, SolutionsView

router = SimpleRouter()
# "articulos" es la ruta del contrato; el basename solo nombra las URL internamente.
router.register("articulos", SearchArticleViewSet, basename="article")

urlpatterns = [path("soluciones/", SolutionsView.as_view(), name="solutions")] + router.urls
