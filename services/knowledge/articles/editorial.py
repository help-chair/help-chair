"""Transiciones editoriales ORM; el llamador debe autorizar previamente el recurso."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from articles.models import Article, Category
from core.errors import Conflict


@transaction.atomic
def transition_article(identifier, target):
    if target not in (Article.Status.PUBLISHED, Article.Status.ARCHIVED):
        raise ValueError("Destino editorial no permitido.")
    article = Article.objects.select_for_update().get(pk=identifier)
    if article.status == target:
        return article  # Reintento: sin save, nuevas fechas o revalidación de categoría.
    if target == Article.Status.PUBLISHED:
        if article.status != Article.Status.DRAFT:
            raise Conflict(
                "Un artículo archivado no puede publicarse.", error_code="transicion_no_permitida"
            )
        category = Category.objects.select_for_update().filter(pk=article.category_id).first()
        if category is None or not category.is_active:
            raise ValidationError({"category": "Elige una categoría activa para publicar."})
        date_field = "published_at"
    else:
        date_field = "archived_at"
    now = timezone.now()
    article.status = target
    setattr(article, date_field, now)
    article.updated_at = now
    article.full_clean()
    article.save(update_fields=["status", date_field, "updated_at"])
    return article
