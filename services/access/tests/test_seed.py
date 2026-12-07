"""Pruebas de `manage.py seed`, que carga el catálogo de roles y permisos.

Este comando no tenía pruebas y es el que decide qué permisos lleva cada rol,
o sea lo que termina dentro del claim `permisos` de todos los tokens. Si alguien
le mueve un permiso a un rol, se entera aquí y no en producción de otro equipo.

También cubre la cuenta de servicio que usa Eventos, incluida la reparación del
bloqueo por intentos fallidos, que es lo que la deja inservible si nadie la toca.
"""

from io import StringIO

import pytest
from django.core.management import call_command

from core.models import EstadoUsuario, Permiso, Rol, Usuario


def sembrar():
    salida = StringIO()
    call_command("seed", stdout=salida)
    return salida.getvalue()


def permisos_de_rol(identificador):
    return set(Rol.objects.get(id=identificador).permisos)


# --- El catálogo -------------------------------------------------------------


@pytest.mark.django_db
def test_siembra_los_cuatro_roles():
    sembrar()

    assert Rol.objects.count() == 4
    assert set(Rol.objects.values_list("id", flat=True)) == {
        Rol.ADMINISTRADOR,
        Rol.AGENTE_N2,
        Rol.AGENTE_N1,
        Rol.USUARIO_FINAL,
    }


@pytest.mark.django_db
def test_cada_rol_carga_los_permisos_que_le_tocan():
    sembrar()

    assert permisos_de_rol(Rol.ADMINISTRADOR) == {
        Permiso.TICKETS_VER,
        Permiso.TICKETS_ATENDER,
        Permiso.TICKETS_ESCALAR,
        Permiso.TICKETS_RESOLVER,
        Permiso.EMPRESA_CONFIGURAR,
        Permiso.USUARIOS_ADMINISTRAR,
    }
    assert permisos_de_rol(Rol.AGENTE_N2) == {
        Permiso.TICKETS_VER,
        Permiso.TICKETS_ATENDER,
        Permiso.TICKETS_ESCALAR,
        Permiso.TICKETS_RESOLVER,
    }
    assert permisos_de_rol(Rol.AGENTE_N1) == {
        Permiso.TICKETS_VER,
        Permiso.TICKETS_ATENDER,
        Permiso.TICKETS_ESCALAR,
    }
    assert permisos_de_rol(Rol.USUARIO_FINAL) == {Permiso.TICKETS_VER}


@pytest.mark.django_db
def test_lo_unico_que_separa_a_n2_de_n1_es_tickets_resolver():
    """Decisión 5 del ADR. Si esto falla, los consumidores vuelven a mirar el rol."""
    sembrar()

    diferencia = permisos_de_rol(Rol.AGENTE_N2) - permisos_de_rol(Rol.AGENTE_N1)

    assert diferencia == {Permiso.TICKETS_RESOLVER}
    assert permisos_de_rol(Rol.AGENTE_N1) < permisos_de_rol(Rol.AGENTE_N2)


@pytest.mark.django_db
def test_todos_los_permisos_sembrados_existen_en_el_catalogo():
    """Protege contra una cadena mal escrita en el seed, que es silenciosa."""
    sembrar()

    validos = set(Permiso.values)
    for rol in Rol.objects.all():
        assert set(rol.permisos) <= validos, rol.id


@pytest.mark.django_db
def test_sembrar_dos_veces_no_duplica_ni_cambia_nada():
    sembrar()
    antes = {r.id: (r.nombre, sorted(r.permisos)) for r in Rol.objects.all()}

    salida = sembrar()

    assert Rol.objects.count() == 4
    assert {r.id: (r.nombre, sorted(r.permisos)) for r in Rol.objects.all()} == antes
    assert "actualizado" in salida


@pytest.mark.django_db
def test_sembrar_corrige_un_rol_al_que_le_movieron_los_permisos():
    sembrar()
    rol = Rol.objects.get(id=Rol.AGENTE_N1)
    rol.permisos = [Permiso.TICKETS_VER]
    rol.save(update_fields=["permisos"])

    sembrar()

    assert permisos_de_rol(Rol.AGENTE_N1) == {
        Permiso.TICKETS_VER,
        Permiso.TICKETS_ATENDER,
        Permiso.TICKETS_ESCALAR,
    }


# --- La cuenta de servicio de Eventos ----------------------------------------


@pytest.mark.django_db
def test_sin_variables_de_entorno_la_cuenta_de_servicio_se_omite(monkeypatch):
    monkeypatch.delenv("SERVICE_ACCOUNT_EMAIL", raising=False)
    monkeypatch.delenv("SERVICE_ACCOUNT_PASSWORD", raising=False)

    salida = sembrar()

    assert "omitida" in salida
    assert Usuario.objects.count() == 0


@pytest.mark.django_db
def test_con_variables_crea_la_cuenta_de_servicio_como_n1(monkeypatch):
    monkeypatch.setenv("SERVICE_ACCOUNT_EMAIL", "eventos@empresa-demo.mx")
    monkeypatch.setenv("SERVICE_ACCOUNT_PASSWORD", "clave-de-servicio-123")

    salida = sembrar()

    usuario = Usuario.objects.get(correo="eventos@empresa-demo.mx")
    assert "creada" in salida
    assert usuario.rol_id == Rol.AGENTE_N1
    assert usuario.check_password("clave-de-servicio-123")


@pytest.mark.django_db
def test_sembrar_desbloquea_la_cuenta_de_servicio_bloqueada(monkeypatch):
    monkeypatch.setenv("SERVICE_ACCOUNT_EMAIL", "eventos@empresa-demo.mx")
    monkeypatch.setenv("SERVICE_ACCOUNT_PASSWORD", "clave-de-servicio-123")
    sembrar()
    usuario = Usuario.objects.get(correo="eventos@empresa-demo.mx")
    usuario.estado = EstadoUsuario.BLOQUEADO
    usuario.intentos_fallidos = 3
    usuario.save(update_fields=["estado", "intentos_fallidos"])

    salida = sembrar()

    usuario.refresh_from_db()
    assert "actualizada" in salida
    assert usuario.estado == EstadoUsuario.ACTIVO
    assert usuario.intentos_fallidos == 0


@pytest.mark.django_db
def test_sembrar_renueva_la_contrasena_de_la_cuenta_de_servicio(monkeypatch):
    monkeypatch.setenv("SERVICE_ACCOUNT_EMAIL", "eventos@empresa-demo.mx")
    monkeypatch.setenv("SERVICE_ACCOUNT_PASSWORD", "clave-de-servicio-123")
    sembrar()
    monkeypatch.setenv("SERVICE_ACCOUNT_PASSWORD", "clave-nueva-456")

    sembrar()

    usuario = Usuario.objects.get(correo="eventos@empresa-demo.mx")
    assert usuario.check_password("clave-nueva-456")
