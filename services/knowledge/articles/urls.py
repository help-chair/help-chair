from django.urls import path
from rest_framework.routers import SimpleRouter

from articles.usage_api import UsageView
from articles.views import ArticleViewSet

router = SimpleRouter()
# "articulos" es la ruta del contrato; el basename solo nombra las URL internamente.
router.register("articulos", ArticleViewSet, basename="article")

urlpatterns = [
    path("articulos/<str:id>/usos/", UsageView.as_view(), name="article-usage")
] + router.urls
