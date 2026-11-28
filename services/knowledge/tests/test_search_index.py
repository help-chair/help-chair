"""GIN real y reversibilidad sin retroceder los identificadores ingleses."""

import json

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from articles.models import Article
from articles.search import search_articles

INDEX = "kb_article_search_gin"


@pytest.mark.django_db
def test_natural_gin_plan_and_index_updates():
    rows = [
        Article(title=f"Documento ordinario {i}", content="Equipo cotidiano") for i in range(6000)
    ]
    rows.append(Article(title="Diagnóstico xylorred", content="Equipo especial"))
    Article.objects.bulk_create(rows)
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE articles_article")
        cursor.execute("SELECT pg_get_indexdef(%s::regclass)", [INDEX])
        definition = cursor.fetchone()[0]
    queryset = search_articles(Article.objects.filter(visibility="soporte"), "xylorred")
    # EXPLAIN utiliza el planificador normal: nunca se deshabilita el escaneo secuencial.
    plan = json.loads(queryset.explain(format="json", analyze=True, buffers=True))
    assert INDEX in json.dumps(plan)
    assert "gin" in definition and "spanish" in definition
    assert list(queryset.values_list("id", flat=True)) == [rows[-1].pk]
    Article.objects.filter(pk=rows[-1].pk).update(title="Texto cambiado")
    assert not queryset.exists()
    Article.objects.filter(pk=rows[0].pk).update(content="Nueva xylorred")
    assert list(queryset.values_list("id", flat=True)) == [rows[0].pk]


@pytest.mark.django_db(transaction=True)
def test_reverse_reapply_preserves_rows_and_restores_current_leaves():
    article = Article.objects.create(title="Datos conservados", content="Ejemplo")
    before = Article.objects.values().get(pk=article.pk)
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([("articles", "0002_english_identifiers")])
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass(%s)", [INDEX])
            assert cursor.fetchone()[0] is None
        assert Article.objects.values().get(pk=article.pk) == before
    finally:
        MigrationExecutor(connection).migrate(leaves)
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", [INDEX])
        assert cursor.fetchone()[0] == INDEX
    assert Article.objects.values().get(pk=article.pk) == before
    assert list(search_articles(Article.objects.all(), "conservados")) == [article]
