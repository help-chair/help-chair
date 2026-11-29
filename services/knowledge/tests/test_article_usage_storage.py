"""Restricciones del almacenamiento PostgreSQL; no prueban autenticación o RLS."""

from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError

from articles.models import Article, ArticleUsage


@pytest.fixture
def fields():
    return {
        "article": Article.objects.create(),
        "actor_id": uuid4(),
        "company": "synthetic",
        "interaction_id": uuid4(),
    }


@pytest.mark.django_db
def test_database_uniqueness_and_minimal_fields(fields):
    first = ArticleUsage.objects.create(**fields)
    assert first.recorded_at is not None and str(first) == f"Uso {first.pk}"
    with pytest.raises(IntegrityError), transaction.atomic():
        ArticleUsage.objects.create(**{**fields, "article": Article.objects.create()})
    assert Article.objects.count() == 1 and ArticleUsage.objects.count() == 1
    for changed in ({"actor_id": uuid4()}, {"company": "another"}, {"interaction_id": uuid4()}):
        ArticleUsage.objects.create(**{**fields, **changed})
    assert ArticleUsage.objects.count() == 4
    assert {f.name for f in ArticleUsage._meta.fields} == {
        "id",
        "article",
        "actor_id",
        "company",
        "interaction_id",
        "recorded_at",
    }
    assert ArticleUsage.objects.get(pk=first.pk).article == fields["article"]
    with pytest.raises(ProtectedError):
        fields["article"].delete()


@pytest.mark.django_db
@pytest.mark.parametrize("company", ["", "  \n\t"])
def test_sql_rejects_empty_company_without_full_clean(fields, company):
    with pytest.raises(IntegrityError), transaction.atomic():
        ArticleUsage.objects.create(**{**fields, "company": company})
    assert not ArticleUsage.objects.exists()


@pytest.mark.django_db
def test_company_is_stored_exactly_without_normalizing_or_authorizing(fields):
    first = ArticleUsage.objects.create(**fields)
    other = ArticleUsage.objects.create(**{**fields, "company": " synthetic "})
    assert first.company == "synthetic" and other.company == " synthetic "
    assert first.actor_id == other.actor_id and first.interaction_id == other.interaction_id


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field", ["article", "actor_id", "company", "interaction_id", "recorded_at"]
)
def test_sql_requires_original_non_nullable_fields(fields, field):
    with pytest.raises(IntegrityError), transaction.atomic():
        ArticleUsage.objects.create(**{**fields, field: None})
    assert not ArticleUsage.objects.exists()


@pytest.mark.django_db
def test_sql_article_reference_is_local_and_enforced(fields):
    data = {**fields, "article_id": uuid4()}
    data.pop("article")
    with pytest.raises(IntegrityError), transaction.atomic():
        ArticleUsage.objects.create(**data)
        connection.check_constraints()  # La FK puede estar diferida hasta el commit.
    assert not ArticleUsage.objects.exists()
    assert ArticleUsage._meta.get_field("article").remote_field.model is Article
    assert not ArticleUsage._meta.get_field("actor_id").is_relation
    assert not ArticleUsage._meta.get_field("interaction_id").is_relation


@pytest.mark.django_db
def test_outer_rollback_discards_only_the_new_usage(fields):
    before = Article.objects.values().get(pk=fields["article"].pk)
    with pytest.raises(RuntimeError), transaction.atomic():
        ArticleUsage.objects.create(**fields)
        raise RuntimeError("synthetic caller failure")
    assert not ArticleUsage.objects.exists()
    assert Article.objects.values().get(pk=fields["article"].pk) == before


@pytest.mark.django_db(transaction=True)
def test_migration_reverse_reapply_and_constraints_preserve_articles():
    targets = MigrationExecutor(connection).loader.graph.leaf_nodes()
    article = Article.objects.create(title="Artículo conservado")
    before = Article.objects.values().get(pk=article.pk)
    ArticleUsage.objects.create(
        article=article, actor_id=uuid4(), company="synthetic", interaction_id=uuid4()
    )
    try:
        MigrationExecutor(connection).migrate([("articles", "0003_article_search_gin")])
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('articles_articleusage')")
            assert cursor.fetchone()[0] is None
            cursor.execute("SELECT to_regclass('kb_article_search_gin')")
            assert cursor.fetchone()[0] == "kb_article_search_gin"
        assert Article.objects.values().get(pk=article.pk) == before
    finally:
        MigrationExecutor(connection).migrate(targets)
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, "articles_articleusage")
    unique = constraints["kb_usage_interaction_unique"]
    assert unique["unique"] and unique["columns"] == ["company", "actor_id", "interaction_id"]
    assert constraints["kb_usage_company_not_blank"]["check"]
    assert any(item["foreign_key"] == ("articles_article", "id") for item in constraints.values())
    assert not ArticleUsage.objects.exists()  # Revertir CreateModel elimina sus registros.
    ArticleUsage.objects.create(
        article=article, actor_id=uuid4(), company="synthetic", interaction_id=uuid4()
    )
    assert ArticleUsage.objects.count() == 1
    assert Article.objects.values().get(pk=article.pk) == before
