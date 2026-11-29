"""Autorización cerrada: las asociaciones de dominio requieren acuerdo revisado.

JWT válido identifica al principal; ninguna pertenencia a rol concede acceso por sí sola.
Las tablas permanecen None en producción. Solo las pruebas declaran asociaciones explícitas.
"""

from rest_framework.exceptions import NotAuthenticated

from articles.models import Article
from core.identity import Identity
from core.permissions import OperationPermission

ARTICLE_SCOPES = dict.fromkeys(
    ("articles.list", "articles.retrieve", "articles.create", "articles.update")
)


def article_scope(request, view):
    operation = getattr(view, "operation", None)
    scope = ARTICLE_SCOPES.get(operation) if isinstance(operation, str) else None
    if not isinstance(scope, frozenset) or not scope or not scope <= {"empresa", "soporte"}:
        return frozenset()
    return scope


class ArticlePermission(OperationPermission):
    def has_permission(self, request, view):
        scope = article_scope(request, view)
        editorial = getattr(view, "operation", None) in ("articles.create", "articles.update")
        return bool(
            super().has_permission(request, view)
            and scope
            and (not editorial or "soporte" in scope)
        )

    def has_object_permission(self, request, view, obj):
        return (
            self.has_permission(request, view)
            and visible_articles(request, type(obj).objects.filter(pk=obj.pk)).exists()
        )


def visible_articles(request, queryset):
    view = (getattr(request, "parser_context", None) or {}).get("view")
    if view is None or not ArticlePermission().has_permission(request, view):
        return queryset.none()
    scope = article_scope(request, view)
    if "soporte" in scope:
        return queryset
    if "empresa" in scope:
        return queryset.filter(
            status=Article.Status.PUBLISHED, visibility=Article.Visibility.COMPANY
        )
    return queryset.none()


def author_id_for(request):
    user = request.user
    if not isinstance(user, Identity) or not user.is_authenticated:
        raise NotAuthenticated()
    return user.id
