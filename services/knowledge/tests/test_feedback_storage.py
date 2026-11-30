from datetime import timedelta
from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError

from articles.models import Article, ArticleFeedback, ArticleUsage


def usage():
    return ArticleUsage.objects.create(
        article=Article.objects.create(),
        actor_id=uuid4(),
        company="synthetic",
        interaction_id=uuid4(),
    )


@pytest.mark.django_db
def test_unique_dates_and_protect():
    row = usage()
    feedback = ArticleFeedback.objects.create(usage=row, is_helpful=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        ArticleFeedback.objects.bulk_create([ArticleFeedback(usage=row, is_helpful=False)])
    with pytest.raises(IntegrityError), transaction.atomic():
        ArticleFeedback.objects.filter(pk=feedback.pk).update(
            updated_at=feedback.created_at - timedelta(seconds=1)
        )
    with pytest.raises(ProtectedError):
        row.delete()
    assert ArticleFeedback.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_0005_preserves_usage_and_article():
    row = usage()
    before = ArticleUsage.objects.values().get(pk=row.pk)
    targets = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        MigrationExecutor(connection).migrate([("articles", "0004_article_usage")])
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('articles_articlefeedback')")
            assert cursor.fetchone()[0] is None
        assert ArticleUsage.objects.values().get(pk=row.pk) == before
    finally:
        MigrationExecutor(connection).migrate(targets)
    assert ArticleUsage.objects.values().get(pk=row.pk) == before
    assert Article.objects.filter(pk=row.article_id).exists()
    ArticleFeedback.objects.create(usage=row, is_helpful=False)
    assert not MigrationExecutor(connection).migration_plan(targets)
