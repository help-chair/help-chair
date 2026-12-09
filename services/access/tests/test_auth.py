"""Pruebas del login con JWT.

La respuesta usa los nombres del contrato (``acceso``, ``refresco``,
``token_tipo``, ``expira_en``, ``usuario``), no los de SimpleJWT.
"""

import io
import json
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import AccessToken

from core.models import Departamento, EstadoUsuario, Permiso, Rol

LOGIN = "/api/access/v1/login"
REFRESH = "/api/access/v1/refresh"
CORREO = "ana@empresa-demo.mx"
CLAVE = "clave-de-prueba-123"

Usuario = get_user_model()


@pytest.fixture
def rol_agente(db):
    return Rol.objects.create(
        id=Rol.AGENTE_N1,
        nombre="Agente N1",
        permisos=[Permiso.TICKETS_VER, Permiso.TICKETS_ATENDER],
    )


@pytest.fixture
def usuario(db, rol_agente):
    return Usuario.objects.create_user(
        correo=CORREO, password=CLAVE, nombre="Ana Ruiz", rol=rol_agente
    )


def _login(client, correo=CORREO, clave=CLAVE):
    return client.post(
        LOGIN, {"correo": correo, "password": clave}, content_type="application/json"
    )


def _refrescar(client, refresco):
    return client.post(REFRESH, {"refresco": refresco}, content_type="application/json")


@pytest.mark.django_db
def test_login_entrega_la_sesion_del_contrato(client, usuario, settings):
    respuesta = _login(client)

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["acceso"]
    assert cuerpo["refresco"]
    assert cuerpo["token_tipo"] == "Bearer"
    vigencia = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]
    assert cuerpo["expira_en"] == int(vigencia.total_seconds())
    # Los nombres en inglés de SimpleJWT no deben asomar: el frontend no los lee.
    assert "access" not in cuerpo
    assert "refresh" not in cuerpo


@pytest.mark.django_db
def test_la_sesion_trae_al_usuario_con_sus_permisos(client, usuario):
    sesion = _login(client).json()["usuario"]

    assert sesion["id"] == str(usuario.id)
    assert sesion["correo"] == CORREO
    assert sesion["nombre"] == "Ana Ruiz"
    assert sesion["rol"] == Rol.AGENTE_N1
    assert sesion["estado"] == EstadoUsuario.ACTIVO
    assert sesion["permisos"] == [Permiso.TICKETS_VER, Permiso.TICKETS_ATENDER]
    assert sesion["onboarding_completed"] is False
    assert sesion["departamento"] is None


@pytest.mark.django_db
def test_la_sesion_nombra_el_departamento_cuando_lo_hay(client, usuario):
    usuario.departamento = Departamento.objects.create(nombre="Sistemas")
    usuario.save(update_fields=["departamento"])

    assert _login(client).json()["usuario"]["departamento"] == "Sistemas"


@pytest.mark.django_db
def test_el_token_lleva_los_claims_del_contrato(client, usuario, settings):
    token = AccessToken(_login(client).json()["acceso"])

    assert token["empresa"] == settings.EMPRESA_ID
    assert token["rol"] == Rol.AGENTE_N1
    assert token["permisos"] == [Permiso.TICKETS_VER, Permiso.TICKETS_ATENDER]
    assert token["sub"] == str(usuario.id)
    assert token["exp"] > token["iat"]


@pytest.mark.django_db
def test_un_usuario_sin_rol_entra_como_usuario_final(client):
    Usuario.objects.create_user(correo="sin.rol@empresa-demo.mx", password=CLAVE)

    token = AccessToken(_login(client, correo="sin.rol@empresa-demo.mx").json()["acceso"])

    assert token["rol"] == Rol.USUARIO_FINAL
    assert token["permisos"] == []


@pytest.mark.django_db
def test_contrasena_incorrecta_devuelve_401_con_la_forma_del_contrato(client, usuario):
    respuesta = _login(client, clave="no-es-la-clave")

    assert respuesta.status_code == 401
    cuerpo = respuesta.json()
    assert cuerpo["codigo"] == "credenciales_invalidas"
    assert cuerpo["detalle"]
    assert "detail" not in cuerpo


@pytest.mark.django_db
def test_usuario_inexistente_responde_lo_mismo_que_contrasena_mala(client, db):
    respuesta = _login(client, correo="nadie@empresa-demo.mx")

    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "credenciales_invalidas"


@pytest.mark.django_db
def test_un_invitado_recibe_403_y_no_401(client, usuario):
    usuario.estado = EstadoUsuario.INVITADO
    usuario.save(update_fields=["estado"])

    respuesta = _login(client)

    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "cuenta_no_activada"


@pytest.mark.django_db
def test_un_bloqueado_recibe_423(client, usuario):
    usuario.estado = EstadoUsuario.BLOQUEADO
    usuario.save(update_fields=["estado"])

    respuesta = _login(client)

    assert respuesta.status_code == 423
    assert respuesta.json()["codigo"] == "cuenta_bloqueada"


@pytest.mark.django_db
def test_un_suspendido_no_entra_y_no_se_delata(client, usuario):
    usuario.estado = EstadoUsuario.SUSPENDIDO
    usuario.save(update_fields=["estado"])

    respuesta = _login(client)

    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "credenciales_invalidas"


@pytest.mark.django_db
def test_login_sin_correo_marca_el_campo(client, db):
    respuesta = client.post(LOGIN, {"password": CLAVE}, content_type="application/json")

    assert respuesta.status_code == 400
    cuerpo = respuesta.json()
    assert cuerpo["codigo"] == "datos_invalidos"
    assert "correo" in cuerpo["campos"]


@pytest.mark.django_db
def test_entrar_bien_limpia_los_intentos_fallidos(client, usuario):
    usuario.intentos_fallidos = 3
    usuario.save(update_fields=["intentos_fallidos"])

    _login(client)

    usuario.refresh_from_db()
    assert usuario.intentos_fallidos == 0


@pytest.mark.django_db
def test_refresh_entrega_una_sesion_nueva(client, usuario):
    refresco = _login(client).json()["refresco"]

    respuesta = _refrescar(client, refresco)

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["acceso"]
    assert cuerpo["usuario"]["correo"] == CORREO


@pytest.mark.django_db
def test_el_token_refrescado_conserva_los_claims(client, usuario, settings):
    refresco = _login(client).json()["refresco"]

    token = AccessToken(_refrescar(client, refresco).json()["acceso"])

    assert token["empresa"] == settings.EMPRESA_ID
    assert token["rol"] == Rol.AGENTE_N1
    assert token["permisos"] == [Permiso.TICKETS_VER, Permiso.TICKETS_ATENDER]


@pytest.mark.django_db
def test_refresh_invalido_devuelve_401(client, db):
    respuesta = _refrescar(client, "token-inventado")

    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "token_invalido"


@pytest.mark.django_db
def test_refresh_sin_el_campo_devuelve_400(client, db):
    respuesta = client.post(REFRESH, {}, content_type="application/json")

    assert respuesta.status_code == 400
    assert respuesta.json()["codigo"] == "datos_invalidos"


@pytest.mark.django_db
def test_refresh_de_una_cuenta_suspendida_deja_de_servir(client, usuario):
    refresco = _login(client).json()["refresco"]
    usuario.estado = EstadoUsuario.SUSPENDIDO
    usuario.save(update_fields=["estado"])

    respuesta = _refrescar(client, refresco)

    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "token_invalido"


@pytest.mark.django_db
def test_un_intento_fallido_se_cuenta(client, usuario):
    _login(client, clave="no-es-la-clave")

    usuario.refresh_from_db()
    assert usuario.intentos_fallidos == 1


@pytest.mark.django_db
def test_al_tercer_intento_fallido_la_cuenta_se_bloquea(client, usuario, settings):
    settings.INTENTOS_ANTES_DE_BLOQUEAR = 3

    assert _login(client, clave="mal").status_code == 401
    assert _login(client, clave="mal").status_code == 401
    respuesta = _login(client, clave="mal")

    assert respuesta.status_code == 423
    assert respuesta.json()["codigo"] == "cuenta_bloqueada"
    usuario.refresh_from_db()
    assert usuario.estado == EstadoUsuario.BLOQUEADO


@pytest.mark.django_db
def test_bloqueada_sigue_en_423_aunque_la_clave_sea_la_buena(client, usuario, settings):
    settings.INTENTOS_ANTES_DE_BLOQUEAR = 3
    for _ in range(3):
        _login(client, clave="mal")

    assert _login(client).status_code == 423


@pytest.mark.django_db
def test_un_correo_inexistente_no_deja_rastro(client, db):
    respuesta = _login(client, correo="nadie@empresa-demo.mx", clave="mal")

    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "credenciales_invalidas"


@pytest.mark.django_db
def test_desbloquear_devuelve_el_acceso(client, usuario, settings):
    settings.INTENTOS_ANTES_DE_BLOQUEAR = 3
    for _ in range(3):
        _login(client, clave="mal")
    usuario.refresh_from_db()

    usuario.desbloquear()

    assert _login(client).status_code == 200
    usuario.refresh_from_db()
    assert usuario.intentos_fallidos == 0
    assert usuario.estado == EstadoUsuario.ACTIVO


class _RespuestaFalsaHTTP:
    def __init__(self, payload: dict):
        self._cuerpo = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.mark.django_db
def test_login_resuelve_empresa_via_gateway_y_emite_claim(client, usuario, settings):
    settings.GATEWAY_URL = "http://gateway:8000"
    settings.EMPRESA_ID = "empresa-demo"

    with patch(
        "urllib.request.urlopen",
        return_value=_RespuestaFalsaHTTP(
            {"subdomain": "empresa-demo", "url": "https://empresa-demo.help-chair.com"}
        ),
    ) as mock_urlopen:
        respuesta = _login(client)

    assert respuesta.status_code == 200
    assert mock_urlopen.call_count == 1
    token = AccessToken(respuesta.json()["acceso"])
    assert token["empresa"] == "empresa-demo"


@pytest.mark.django_db
def test_login_rechaza_dominio_desconocido_en_gateway(client, usuario, settings):
    settings.GATEWAY_URL = "http://gateway:8000"
    error_404 = urllib.error.HTTPError(
        url="http://gateway:8000/api/public/v1/lookup",
        code=404,
        msg="Not Found",
        hdrs=None,
        fp=io.BytesIO(b'{"code":"not_found","detail":"Sin coincidencia"}'),
    )

    with patch("urllib.request.urlopen", side_effect=error_404):
        respuesta = _login(client)

    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "dominio_no_registrado"


@pytest.mark.django_db
def test_login_rechaza_correo_de_otra_empresa_en_gateway(client, usuario, settings):
    settings.GATEWAY_URL = "http://gateway:8000"
    settings.EMPRESA_ID = "empresa-demo"

    with patch(
        "urllib.request.urlopen",
        return_value=_RespuestaFalsaHTTP(
            {"subdomain": "otra-empresa", "url": "https://otra-empresa.help-chair.com"}
        ),
    ):
        respuesta = _login(client)

    assert respuesta.status_code == 403
    assert respuesta.json()["codigo"] == "empresa_no_corresponde"


@pytest.mark.django_db
def test_login_valida_dominio_local_cuando_se_configura_lista(client, usuario, settings):
    settings.GATEWAY_URL = ""
    settings.EMPRESA_DOMINIOS = ["empresa-demo.mx"]

    assert _login(client).status_code == 200

    Usuario.objects.create_user(correo="externo@gmail.com", password=CLAVE)
    fallo = _login(client, correo="externo@gmail.com")
    assert fallo.status_code == 403
    assert fallo.json()["codigo"] == "dominio_no_registrado"
