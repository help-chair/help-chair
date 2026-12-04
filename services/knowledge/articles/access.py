"""Política #255: visibilidad previa a conteos, estado y propiedad del principal."""

from django.db.models import Q
from rest_framework.exceptions import NotAuthenticated, PermissionDenied

from articles.models import Article
from core.identity import Identity
from core.permissions import OPERATION_PERMISSIONS, SENIOR_ROLES, SUPPORT_ROLES, OperationPermission

ARTICLE_SCOPES = {
    operation: frozenset({"empresa", "soporte"}) for operation in OPERATION_PERMISSIONS
}


def article_scope(request, view):
    operation = getattr(view, "operation", None)
    scope = ARTICLE_SCOPES.get(operation) if isinstance(operation, str) else None
    if not isinstance(scope, frozenset) or not scope or not scope <= {"empresa", "soporte"}:
        return frozenset()
    user = request.user
    if not isinstance(user, Identity):
        return frozenset()
    support = user.role in SUPPORT_ROLES and "tickets:atender" in user.permissions
    return scope & (frozenset({"empresa", "soporte"}) if support else frozenset({"empresa"}))


class ArticlePermission(OperationPermission):
    def has_permission(self, request, view):
        scope = article_scope(request, view)
        editorial = getattr(view, "operation", None) in {
            "articles.create",
            "articles.update",
            "articles.publish",
            "articles.archive",
        }
        return bool(
            super().has_permission(request, view)
            and scope
            and (not editorial or "soporte" in scope)
        )

    def has_object_permission(self, request, view, obj):
        if not self.has_permission(request, view):
            return False
        if (
            getattr(view, "operation", None) == "articles.update"
            and request.user.role == "agente_n1"
        ):
            return str(obj.author_id) == request.user.id
        return visible_articles(request, type(obj).objects.filter(pk=obj.pk)).exists()


def visible_articles(request, queryset):
    view = (getattr(request, "parser_context", None) or {}).get("view")
    if view is None or not ArticlePermission().has_permission(request, view):
        return queryset.none()
    user = request.user
    scope = article_scope(request, view)
    if "soporte" in scope:
        if user.role in SENIOR_ROLES:
            return queryset
        return queryset.filter(
            Q(status=Article.Status.PUBLISHED) | Q(status=Article.Status.DRAFT, author_id=user.id)
        )
    return queryset.filter(status=Article.Status.PUBLISHED, visibility=Article.Visibility.COMPANY)


def check_visibility_write(request, data, article=None):
    desired = data.get(
        "visibility", Article.Visibility.SUPPORT if article is None else article.visibility
    )
    changing = desired != (Article.Visibility.SUPPORT if article is None else article.visibility)
    if changing and not (
        request.user.role in SENIOR_ROLES
        and {"tickets:atender", "tickets:escalar"} <= request.user.permissions
    ):
        raise PermissionDenied("Cambio de audiencia no autorizado.")


def author_id_for(request):
    user = request.user
    if not isinstance(user, Identity) or not user.is_authenticated:
        raise NotAuthenticated()
    return user.id
