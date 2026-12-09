from io import StringIO

import pytest
from django.core.management import call_command

from peticiones.management.commands.cargar_catalogo import CATALOGO_INICIAL
from peticiones.models import CatalogItem

pytestmark = pytest.mark.django_db

NOMBRES = [nombre for nombre, _ in CATALOGO_INICIAL]


def cargar():
    out = StringIO()
    call_command("cargar_catalogo", stdout=out)
    return out.getvalue()


def test_crea_los_servicios_del_catalogo_activos():
    salida = cargar()

    servicios = CatalogItem.objects.filter(name__in=NOMBRES)
    assert servicios.count() == len(CATALOGO_INICIAL) == 8
    assert all(servicio.is_active for servicio in servicios)
    assert all(servicio.description for servicio in servicios)
    assert "8 servicios nuevos" in salida


def test_correrlo_dos_veces_no_duplica():
    cargar()
    salida = cargar()

    assert CatalogItem.objects.count() == 8
    assert "0 servicios nuevos" in salida


def test_no_cambia_lo_que_la_empresa_ya_edito():
    CatalogItem.objects.create(
        name="Cuenta de VPN", description="Solo para gerentes.", is_active=False
    )

    cargar()

    vpn = CatalogItem.objects.get(name="Cuenta de VPN")
    assert vpn.description == "Solo para gerentes."
    assert vpn.is_active is False
    assert CatalogItem.objects.count() == 8


def test_respeta_servicios_propios_de_la_empresa():
    CatalogItem.objects.create(name="Renta de proyector")

    cargar()

    assert CatalogItem.objects.filter(name="Renta de proyector").exists()
    assert CatalogItem.objects.count() == 9
