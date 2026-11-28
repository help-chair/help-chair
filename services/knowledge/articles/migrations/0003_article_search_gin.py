"""Índice funcional español: título A, contenido B; conserva las filas existentes."""

from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("articles", "0002_english_identifiers")]

    operations = [
        migrations.AddIndex(
            model_name="article",
            index=GinIndex(
                SearchVector("title", config="spanish", weight="A")
                + SearchVector("content", config="spanish", weight="B"),
                name="kb_article_search_gin",
            ),
        ),
    ]
