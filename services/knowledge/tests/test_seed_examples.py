"""Fixture de ejemplos de la demo (kb_ejemplos.json): artículos claros y válidos."""

import pytest
from django.core.management import call_command

from articles.models import Article, Category
from articles.search import search_articles

pytestmark = pytest.mark.django_db

CATEGORIES = {"red", "accesos", "correo", "impresoras", "software", "base_datos"}


def _load():
    call_command("loaddata", "kb_ejemplos", verbosity=0)


def test_examples_load_valid_and_reload_without_duplicates():
    _load()
    before = set(Article.objects.values_list("pk", flat=True))
    _load()
    assert set(Category.objects.values_list("code", flat=True)) == CATEGORIES
    assert set(Article.objects.values_list("pk", flat=True)) == before
    assert Article.objects.count() == 16
    for article in Article.objects.all():
        article.full_clean()


def test_examples_cover_every_state_and_audience():
    _load()
    published = Article.objects.filter(status=Article.Status.PUBLISHED)
    assert published.filter(visibility=Article.Visibility.COMPANY).count() >= 10
    assert published.filter(visibility=Article.Visibility.SUPPORT).exists()
    assert Article.objects.filter(status=Article.Status.DRAFT).count() == 1
    assert Article.objects.filter(status=Article.Status.ARCHIVED).count() == 1


def test_every_example_has_a_title_summary_and_steps():
    _load()
    for article in Article.objects.all():
        lines = [line for line in article.content.splitlines() if line.strip()]
        assert article.title.strip(), article.pk
        assert not lines[0].startswith("1."), article.pk
        assert len(lines) >= 3, article.pk
        assert "ficticio" not in article.content.lower(), article.pk


def test_examples_replace_the_placeholder_texts_of_kb_demo():
    call_command("loaddata", "kb_demo", verbosity=0)
    _load()
    assert not Article.objects.filter(title="").exists()
    assert not Article.objects.filter(content__icontains="ficticio").exists()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("wifi", "No tengo Wi-Fi en el edificio"),
        ("contraseña", "Restablecer mi contraseña"),
        ("impresora", "La impresora no imprime o deja documentos en cola"),
        ("vpn", "Conectarme a la VPN desde casa"),
    ],
)
def test_examples_are_found_by_common_words(text, expected):
    _load()
    published = Article.objects.filter(status=Article.Status.PUBLISHED)
    titles = list(search_articles(published, text).values_list("title", flat=True))
    assert expected in titles
