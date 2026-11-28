"""Búsqueda PostgreSQL independiente de la autorización y del transporte HTTP."""

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector


def article_vector():
    # Expresión idéntica al índice funcional de 0003; sin columna derivada.
    return SearchVector("title", config="spanish", weight="A") + SearchVector(
        "content", config="spanish", weight="B"
    )


def search_articles(queryset, text):
    query = SearchQuery(text, config="spanish", search_type="plain")
    return (
        queryset.alias(search_vector=article_vector())
        .filter(search_vector=query)
        .alias(search_rank=SearchRank(article_vector(), query))
        .order_by("-search_rank", "id")
    )
