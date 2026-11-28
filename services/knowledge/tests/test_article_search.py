"""Relevancia y conservación del alcance del queryset en PostgreSQL."""

from uuid import UUID

import pytest
from django.db import connection

from articles.models import Article
from articles.search import article_vector, search_articles
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db


def ids(queryset, text):
    return list(search_articles(queryset, text).values_list("id", flat=True))


def test_spanish_stemming_and_title_weight():
    title = ArticleFactory(title="Conexiones", content="Restaurar equipo")
    content = ArticleFactory(title="Guía", content="Conexión")
    ArticleFactory(title="Sin relación", content="Impresoras")
    assert connection.vendor == "postgresql"
    assert ids(Article.objects.all(), "conexión") == [title.pk, content.pk]
    assert ids(Article.objects.all(), "las conexiones y equipo") == [title.pk]


@pytest.mark.parametrize("text", ["", " ", "y de la", "conexión | impresora", "inexistente"])
def test_plain_query_and_empty_lexemes(text):
    ArticleFactory(title="Conexiones", content="Equipo")
    ArticleFactory(title="Impresoras", content="Tóner")
    assert ids(Article.objects.all(), text) == []


def test_tie_break_and_slices_are_stable():
    expected = [UUID(int=value) for value in range(1, 6)]
    for identifier in reversed(expected):
        ArticleFactory(id=identifier, title="Conexiones", content="Equipo")
    queryset = search_articles(Article.objects.all(), "conexión")
    assert list(queryset.values_list("id", flat=True)) == expected
    assert list(queryset[:2].values_list("id", flat=True)) == expected[:2]
    assert list(queryset[2:4].values_list("id", flat=True)) == expected[2:4]
    assert list(queryset[4:].values_list("id", flat=True)) == expected[4:]


def test_filters_are_preserved_before_count_and_slicing():
    visible = ArticleFactory(
        title="Conexiones",
        status=Article.Status.PUBLISHED,
        visibility=Article.Visibility.COMPANY,
    )
    ArticleFactory(title="Conexiones", status=Article.Status.DRAFT)
    ArticleFactory(title="Conexiones", status=Article.Status.ARCHIVED)
    ArticleFactory(title="Conexiones", status=Article.Status.PUBLISHED)
    scoped = Article.objects.filter(status="publicado", visibility="empresa")
    result = search_articles(scoped, "conexión")
    assert result.count() == 1
    assert list(result[:1]) == [visible]
    assert ids(scoped.filter(category_id="desconocida"), "conexión") == []
    assert ids(Article.objects.none(), "conexión") == []


def test_queryset_remains_lazy_and_does_not_expose_rank_as_field(django_assert_num_queries):
    with django_assert_num_queries(0):
        result = search_articles(Article.objects.all(), "conexión")
    ArticleFactory(title="Conexiones")
    row = result.get()
    assert not hasattr(row, "search_vector")
    assert not hasattr(row, "search_rank")


def test_model_index_matches_runtime_vector():
    index = next(index for index in Article._meta.indexes if index.name == "kb_article_search_gin")
    assert index.expressions == (article_vector(),)
