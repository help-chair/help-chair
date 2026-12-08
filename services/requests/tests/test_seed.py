"""`make seed` (dev y testing): el catálogo debe tener los servicios que ofrece la pantalla.

El frontend busca por nombre, en GET /servicios/, el id del servicio que el usuario eligió
(frontend/src/features/requests/api.ts). Si falta alguno, la petición no se puede registrar.
"""

import pytest
from django.core.management import call_command

from peticiones.management.commands.seed import FRONTEND_CATALOG
from peticiones.models import CatalogItem, ServiceRequest

pytestmark = pytest.mark.django_db


def test_seed_da_de_alta_los_servicios_de_la_pantalla():
    call_command("seed")

    activos = set(CatalogItem.objects.filter(is_active=True).values_list("name", flat=True))
    for nombre, _ in FRONTEND_CATALOG:
        assert nombre in activos


def test_los_ids_no_siguen_el_orden_de_la_pantalla():
    """El caso de la revisión del #465: con la seed, el id 2 no es «Periféricos»."""
    call_command("seed")

    perifericos = CatalogItem.objects.get(name="Periféricos")
    posicion_en_pantalla = [nombre for nombre, _ in FRONTEND_CATALOG].index("Periféricos") + 1
    assert perifericos.pk != posicion_en_pantalla


def test_seed_es_idempotente():
    call_command("seed")
    servicios, peticiones = CatalogItem.objects.count(), ServiceRequest.objects.count()

    call_command("seed")

    assert CatalogItem.objects.count() == servicios
    assert ServiceRequest.objects.count() == peticiones
