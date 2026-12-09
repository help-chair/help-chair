"""Pruebas de `/logout`.

Lo que se revoca es el **refresco**, no el acceso: el de acceso dura 15 minutos
y se valida por firma, sin consultar la base. Cerrar sesión corta la capacidad
de pedir uno nuevo.
"""

import pytest
from django.contrib.auth import get_user_model

from core.models import Permiso, Rol

LOGIN = "/api/access/v1/login"
LOGOUT = "/api/access/v1/logout"
REFRESH = "/api/access/v1/refresh"
CORREO = "ana@empresa-demo.mx"
PASSWORD = "clave-de-prueba-123"

Usuario = get_user_model()


@pytest.fixture
def usuario(db):
    rol = Rol.objects.create(id=Rol.AGENTE_N1, nombre="Agente N1", permisos=[Permiso.TICKETS_VER])
    return Usuario.objects.create_user(correo=CORREO, password=PASSWORD, nombre="Ana Ruiz", rol=rol)


def iniciar_sesion(client):
    respuesta = client.post(
        LOGIN, {"correo": CORREO, "password": PASSWORD}, content_type="application/json"
    )
    assert respuesta.status_code == 200, respuesta.content
    cuerpo = respuesta.json()
    return cuerpo["acceso"], cuerpo["refresco"]


def cerrar_sesion(client, acceso, refresco):
    return client.post(
        LOGOUT,
        {"refresco": refresco},
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {acceso}",
    )


@pytest.mark.django_db
def test_cerrar_sesion_responde_204(client, usuario):
    acceso, refresco = iniciar_sesion(client)

    assert cerrar_sesion(client, acceso, refresco).status_code == 204


@pytest.mark.django_db
def test_el_refresco_revocado_ya_no_sirve(client, usuario):
    acceso, refresco = iniciar_sesion(client)
    cerrar_sesion(client, acceso, refresco)

    respuesta = client.post(REFRESH, {"refresco": refresco}, content_type="application/json")

    assert respuesta.status_code == 401


@pytest.mark.django_db
def test_sin_sesion_no_se_puede_cerrar_sesion(client, usuario):
    _, refresco = iniciar_sesion(client)

    respuesta = client.post(LOGOUT, {"refresco": refresco}, content_type="application/json")

    assert respuesta.status_code == 401


@pytest.mark.django_db
def test_un_refresco_invalido_tambien_responde_204(client, usuario):
    """El contrato lo pide así: responder distinto delataría qué tokens siguen vivos."""
    acceso, _ = iniciar_sesion(client)

    assert cerrar_sesion(client, acceso, "esto-no-es-un-token").status_code == 204


@pytest.mark.django_db
def test_cerrar_dos_veces_no_truena(client, usuario):
    acceso, refresco = iniciar_sesion(client)
    cerrar_sesion(client, acceso, refresco)

    assert cerrar_sesion(client, acceso, refresco).status_code == 204


@pytest.mark.django_db
def test_sin_el_campo_refresco_responde_400(client, usuario):
    acceso, _ = iniciar_sesion(client)
    client.cookies.clear()

    respuesta = client.post(
        LOGOUT, {}, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {acceso}"
    )

    assert respuesta.status_code == 400


@pytest.mark.django_db
def test_login_entrega_cookie_httponly_con_samesite_y_csrf(client, usuario, settings):
    settings.REFRESH_COOKIE_SECURE = False
    respuesta = client.post(
        LOGIN, {"correo": CORREO, "password": PASSWORD}, content_type="application/json"
    )

    assert respuesta.status_code == 200
    cookie_refresco = respuesta.cookies[settings.REFRESH_COOKIE_NAME]
    assert cookie_refresco.value == respuesta.json()["refresco"]
    assert cookie_refresco["httponly"] is True
    assert cookie_refresco["samesite"] == settings.REFRESH_COOKIE_SAMESITE
    assert cookie_refresco["path"] == settings.REFRESH_COOKIE_PATH

    cookie_csrf = respuesta.cookies[settings.CSRF_COOKIE_NAME_ACCESS]
    assert cookie_csrf.value
    assert not cookie_csrf["httponly"]


@pytest.mark.django_db
def test_refresh_con_cookie_httponly_y_csrf_sobrevive_recarga(client, usuario, settings):
    settings.REFRESH_COOKIE_SECURE = False
    client.post(LOGIN, {"correo": CORREO, "password": PASSWORD}, content_type="application/json")
    csrf = client.cookies[settings.CSRF_COOKIE_NAME_ACCESS].value

    # Sin enviar `refresco` en el cuerpo: simula recarga de página en el navegador.
    respuesta = client.post(
        REFRESH,
        {},
        content_type="application/json",
        HTTP_X_CSRF_TOKEN=csrf,
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["acceso"]
    assert respuesta.json()["usuario"]["correo"] == CORREO


@pytest.mark.django_db
def test_refresh_con_cookie_sin_csrf_responde_401(client, usuario, settings):
    settings.REFRESH_COOKIE_SECURE = False
    client.post(LOGIN, {"correo": CORREO, "password": PASSWORD}, content_type="application/json")

    respuesta = client.post(REFRESH, {}, content_type="application/json")

    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "csrf_invalido"


@pytest.mark.django_db
def test_logout_con_cookie_y_csrf_revoca_y_limpia_cookies(client, usuario, settings):
    settings.REFRESH_COOKIE_SECURE = False
    login = client.post(
        LOGIN, {"correo": CORREO, "password": PASSWORD}, content_type="application/json"
    )
    acceso = login.json()["acceso"]
    csrf = client.cookies[settings.CSRF_COOKIE_NAME_ACCESS].value

    salida = client.post(
        LOGOUT,
        {},
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {acceso}",
        HTTP_X_CSRF_TOKEN=csrf,
    )

    assert salida.status_code == 204
    assert salida.cookies[settings.REFRESH_COOKIE_NAME].value == ""
    assert salida.cookies[settings.CSRF_COOKIE_NAME_ACCESS].value == ""


@pytest.mark.django_db
def test_logout_con_cookie_sin_csrf_responde_401(client, usuario, settings):
    settings.REFRESH_COOKIE_SECURE = False
    login = client.post(
        LOGIN, {"correo": CORREO, "password": PASSWORD}, content_type="application/json"
    )
    acceso = login.json()["acceso"]

    respuesta = client.post(
        LOGOUT,
        {},
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {acceso}",
    )

    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "csrf_invalido"
