"""Autenticación del servicio access: login con JWT y claims propios.

El token lleva lo que declara ``contracts/access/openapi.yaml``: ``sub``,
``empresa``, ``rol``, ``permisos``, ``iat``, ``exp`` e ``iss``.

La **respuesta** usa los nombres del contrato (``acceso``, ``refresco``,
``token_tipo``, ``expira_en`` y ``usuario``), que son los que ya consume
``frontend/src/api/access.ts``. SimpleJWT devolvería ``access`` y ``refresh``
en inglés por su cuenta, así que las dos vistas traducen antes de responder.
"""

import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.settings import api_settings as ajustes_jwt
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import events
from .errors import ErrorSerializer
from .models import EstadoUsuario, Rol

TOKEN_TIPO = "Bearer"


class CuentaNoActivada(APIException):
    """403 del contrato: la cuenta existe pero sigue en estado ``invitado``."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "cuenta_no_activada"
    default_detail = (
        "La cuenta existe pero todavía no se activa. Usa el enlace de activación "
        "que llegó por correo."
    )


class CuentaBloqueada(APIException):
    """423 del contrato: bloqueada por intentos fallidos."""

    status_code = status.HTTP_423_LOCKED
    default_code = "cuenta_bloqueada"
    default_detail = (
        "La cuenta está bloqueada por intentos fallidos. Pídele a un administrador "
        "que la desbloquee."
    )


class CsrfInvalido(APIException):
    """401 del contrato: petición con cookie httpOnly sin cabecera CSRF válida."""

    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "csrf_invalido"
    default_detail = "Token CSRF ausente o inválido para la sesión por cookie."


def _validar_csrf_cookie(request) -> None:
    """Defensa double-submit cookie cuando el refresco viaja en cookie httpOnly."""
    if request is None:
        raise CsrfInvalido()
    cookie_csrf = (request.COOKIES.get(settings.CSRF_COOKIE_NAME_ACCESS) or "").strip()
    cabecera_csrf = (
        request.META.get(settings.CSRF_HEADER_NAME_ACCESS)
        or request.META.get("HTTP_X_CSRFTOKEN")
        or ""
    ).strip()
    if (
        not cookie_csrf
        or not cabecera_csrf
        or not secrets.compare_digest(cookie_csrf, cabecera_csrf)
    ):
        raise CsrfInvalido()


def _establecer_cookies_sesion(response: Response, refresco: str, request=None) -> Response:
    """Adjunta el refresco en cookie httpOnly y el token CSRF legible por el cliente."""
    max_age = int(ajustes_jwt.REFRESH_TOKEN_LIFETIME.total_seconds())
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresco,
        max_age=max_age,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )
    csrf_actual = ""
    if request is not None:
        csrf_actual = (request.COOKIES.get(settings.CSRF_COOKIE_NAME_ACCESS) or "").strip()
    csrf_valor = csrf_actual or secrets.token_urlsafe(32)
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME_ACCESS,
        value=csrf_valor,
        max_age=max_age,
        path="/",
        domain=settings.REFRESH_COOKIE_DOMAIN,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=False,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )
    return response


def _limpiar_cookies_sesion(response: Response) -> Response:
    """Elimina las cookies de refresco y CSRF al cerrar sesión."""
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=settings.CSRF_COOKIE_NAME_ACCESS,
        path="/",
        domain=settings.REFRESH_COOKIE_DOMAIN,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )
    return response


def rol_de(usuario) -> str:
    """Identificador del rol que va en el token.

    Un usuario sin rol asignado se trata como usuario final, que es el rol con
    menos permisos.
    """
    return str(getattr(usuario, "rol_id", None) or Rol.USUARIO_FINAL)


def permisos_de(usuario) -> list[str]:
    """Permisos efectivos del usuario. El frontend dibuja la navegación con esto."""
    return list(getattr(usuario, "permisos", []) or [])


def onboarding_de(usuario) -> bool:
    """``onboarding_completed`` vive en el perfil (D-25); sin perfil todavía es falso."""
    perfil = getattr(usuario, "perfil", None)
    return bool(getattr(perfil, "onboarding_completado", False))


def usuario_a_dict(usuario) -> dict:
    """Esquema ``Usuario`` del contrato: lo que ven las listas de administración."""
    return {
        "id": str(usuario.id),
        "nombre": usuario.nombre,
        "correo": usuario.correo,
        "rol": rol_de(usuario),
        "departamento": usuario.departamento.nombre if usuario.departamento_id else None,
        "estado": usuario.estado,
        "ultimo_acceso": usuario.last_login.isoformat() if usuario.last_login else None,
        "creado_en": usuario.date_joined.isoformat(),
    }


def usuario_actual(usuario) -> dict:
    """Esquema ``UsuarioActual``: el ``Usuario`` del contrato más permisos y onboarding.

    Lo devuelven el login, el refresco y ``/me``; ``/usuarios`` devuelve solo la
    parte de ``Usuario``, por eso las dos formas salen de la misma función.
    """
    return usuario_a_dict(usuario) | {
        "permisos": permisos_de(usuario),
        "onboarding_completed": onboarding_de(usuario),
    }


def construir_sesion(usuario, acceso: str, refresco: str) -> dict:
    """Esquema ``Sesion`` del contrato."""
    return {
        "acceso": acceso,
        "refresco": refresco,
        "token_tipo": TOKEN_TIPO,
        "expira_en": int(ajustes_jwt.ACCESS_TOKEN_LIFETIME.total_seconds()),
        "usuario": usuario_actual(usuario),
    }


class UsuarioActualSerializer(serializers.Serializer):
    """Solo documenta la respuesta; la sesión se arma en ``usuario_actual``."""

    id = serializers.UUIDField()
    nombre = serializers.CharField()
    correo = serializers.EmailField()
    rol = serializers.CharField()
    departamento = serializers.CharField(allow_null=True)
    estado = serializers.CharField()
    ultimo_acceso = serializers.DateTimeField(allow_null=True)
    creado_en = serializers.DateTimeField()
    permisos = serializers.ListField(child=serializers.CharField())
    onboarding_completed = serializers.BooleanField()


class SesionSerializer(serializers.Serializer):
    acceso = serializers.CharField()
    refresco = serializers.CharField()
    token_tipo = serializers.CharField()
    expira_en = serializers.IntegerField()
    usuario = UsuarioActualSerializer()


class LoginSerializer(TokenObtainPairSerializer):
    """Agrega al token los claims de empresa, rol y permisos.

    La expiración (``exp``), la emisión (``iat``) y el emisor (``iss``) los
    escribe SimpleJWT por su cuenta.
    """

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["empresa"] = settings.EMPRESA_ID
        token["rol"] = rol_de(user)
        token["permisos"] = permisos_de(user)
        return token

    def validate(self, attrs):
        correo = attrs.get(self.username_field, "")
        self._revisar_estado(correo)
        try:
            datos = super().validate(attrs)
        except AuthenticationFailed:
            self._contar_intento_fallido(correo)
            raise
        self.user.registrar_acceso()
        events.login_exitoso(self.user, rol_de(self.user), self.context.get("request"))
        return construir_sesion(self.user, datos["access"], datos["refresh"])

    def _contar_intento_fallido(self, correo: str) -> None:
        """Suma el intento fallido, lo reporta a Eventos y bloquea al llegar al límite.

        Si el bloqueo ocurre justo en este intento, la respuesta cambia de 401 a
        423, para que el frontend pueda decir por qué dejó de servir la contraseña
        en lugar de repetir «credenciales incorrectas».

        Solo se cuentan los intentos contra una cuenta activa: un correo que no
        existe no incrementa ningún contador, y uno invitado o suspendido ya se
        rechazó antes. El **evento** sí se emite en los dos casos: una ráfaga
        contra correos inventados es justo lo que Eventos necesita ver.
        """
        peticion = self.context.get("request")
        usuario = get_user_model().objects.filter(correo__iexact=correo).first()
        if usuario is None or usuario.estado != EstadoUsuario.ACTIVO:
            events.login_fallido(correo, 1, peticion)
            return

        bloqueada = usuario.registrar_intento_fallido(settings.INTENTOS_ANTES_DE_BLOQUEAR)
        events.login_fallido(correo, usuario.intentos_fallidos, peticion)
        if bloqueada:
            events.cuenta_bloqueada(usuario, usuario.intentos_fallidos)
            raise CuentaBloqueada()

    @staticmethod
    def _revisar_estado(correo: str) -> None:
        """Separa «sin activar» y «bloqueada» de unas credenciales incorrectas.

        El contrato lo pide así (403 y 423) porque el frontend muestra un mensaje
        distinto en cada caso. Es una concesión consciente: delata que el correo
        existe. Una contraseña incorrecta sigue devolviendo 401 sin revelar si el
        correo está registrado.
        """
        usuario = get_user_model().objects.filter(correo__iexact=correo).first()
        if usuario is None:
            return
        if usuario.estado == EstadoUsuario.INVITADO:
            raise CuentaNoActivada()
        if usuario.estado == EstadoUsuario.BLOQUEADO:
            raise CuentaBloqueada()


class RefrescoSerializer(serializers.Serializer):
    """Lee el token de refresco desde la cookie httpOnly o desde el cuerpo v1.

    Devuelve la sesión completa, no solo el token nuevo, porque el frontend
    espera el mismo esquema ``Sesion`` que en el login.
    """

    refresco = serializers.CharField(write_only=True, required=False, allow_blank=True)

    def validate(self, attrs):
        peticion = self.context.get("request")
        token_cuerpo = (attrs.get("refresco") or "").strip()
        token_cookie = ""
        if peticion is not None:
            token_cookie = (peticion.COOKIES.get(settings.REFRESH_COOKIE_NAME) or "").strip()

        if token_cuerpo:
            token_crudo = token_cuerpo
        elif token_cookie:
            _validar_csrf_cookie(peticion)
            token_crudo = token_cookie
        else:
            raise serializers.ValidationError({"refresco": "Este campo es requerido."})

        try:
            refresco = RefreshToken(token_crudo)
        except TokenError as error:
            raise InvalidToken(str(error)) from error

        usuario = self._usuario_de(refresco)
        acceso = refresco.access_token
        # Se recalculan por si el rol, los permisos o el dominio cambiaron desde el login.
        acceso["empresa"] = settings.EMPRESA_ID
        acceso["rol"] = rol_de(usuario)
        acceso["permisos"] = permisos_de(usuario)

        return construir_sesion(usuario, str(acceso), token_crudo)

    @staticmethod
    def _usuario_de(refresco):
        identificador = refresco.payload.get(ajustes_jwt.USER_ID_CLAIM)
        usuario = get_user_model().objects.filter(pk=identificador).first()
        if usuario is None or not usuario.is_active:
            raise InvalidToken("El token de refresco ya no corresponde a una cuenta activa.")
        return usuario


@extend_schema(
    tags=["auth"],
    summary="Inicia sesión",
    description=(
        "Valida las credenciales y entrega la sesión: token de acceso, token de "
        "refresco y el usuario con sus permisos. El de acceso lleva los claims "
        "`empresa`, `rol` y `permisos`. Solo entran los usuarios en estado `activo`."
    ),
    responses={
        200: SesionSerializer,
        400: ErrorSerializer,
        401: ErrorSerializer,
        403: ErrorSerializer,
        415: ErrorSerializer,
        423: ErrorSerializer,
    },
)
class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer

    def post(self, request, *args, **kwargs):
        respuesta = super().post(request, *args, **kwargs)
        if respuesta.status_code == status.HTTP_200_OK and isinstance(respuesta.data, dict):
            refresco = respuesta.data.get("refresco")
            if isinstance(refresco, str) and refresco:
                _establecer_cookies_sesion(respuesta, refresco, request=request)
        return respuesta


@extend_schema(
    tags=["auth"],
    summary="Renueva la sesión",
    description="Entrega una sesión nueva a partir de un token de refresco válido.",
    request=RefrescoSerializer,
    responses={
        200: SesionSerializer,
        400: ErrorSerializer,
        401: ErrorSerializer,
        415: ErrorSerializer,
    },
)
class RefreshView(TokenRefreshView):
    serializer_class = RefrescoSerializer

    def post(self, request, *args, **kwargs):
        respuesta = super().post(request, *args, **kwargs)
        if respuesta.status_code == status.HTTP_200_OK and isinstance(respuesta.data, dict):
            refresco = respuesta.data.get("refresco")
            if isinstance(refresco, str) and refresco:
                _establecer_cookies_sesion(respuesta, refresco, request=request)
        return respuesta


class CierreDeSesionSerializer(serializers.Serializer):
    """Cuerpo de `POST /logout`: el refresco si no viaja en cookie httpOnly."""

    refresco = serializers.CharField(write_only=True, required=False, allow_blank=True)


@extend_schema(
    tags=["autenticacion"],
    operation_id="logout",
    summary="Cierra la sesión y revoca el token de refresco",
    description=(
        "Manda a la lista negra el token de refresco. Responde 204 aunque el token "
        "ya no sirviera: si respondiera distinto, serviría para averiguar qué "
        "refrescos siguen vivos."
    ),
    request=CierreDeSesionSerializer,
    responses={204: None},
)
class LogoutView(APIView):
    """`POST /logout`.

    El token de **acceso** no se revoca: vive 15 minutos y es de firma, no de
    estado. Lo que se corta es la capacidad de pedir uno nuevo.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        cuerpo = CierreDeSesionSerializer(data=request.data)
        cuerpo.is_valid(raise_exception=True)
        token_cuerpo = (cuerpo.validated_data.get("refresco") or "").strip()
        token_cookie = (request.COOKIES.get(settings.REFRESH_COOKIE_NAME) or "").strip()

        if token_cuerpo:
            token_crudo = token_cuerpo
        elif token_cookie:
            _validar_csrf_cookie(request)
            token_crudo = token_cookie
        else:
            raise serializers.ValidationError({"refresco": "Este campo es requerido."})

        try:
            RefreshToken(token_crudo).blacklist()
        except TokenError:
            # Token inválido, expirado o ya revocado: la sesión igual queda cerrada.
            pass

        respuesta = Response(status=status.HTTP_204_NO_CONTENT)
        return _limpiar_cookies_sesion(respuesta)


class LlaveJwkSerializer(serializers.Serializer):
    """Una llave pública en formato JWK, tal como la declara el contrato."""

    kty = serializers.CharField(help_text="Familia de la llave; aquí siempre RSA.")
    kid = serializers.CharField(help_text="Identificador de la llave.")
    use = serializers.CharField(help_text="Para qué sirve; aquí siempre sig.")
    alg = serializers.CharField(help_text="Algoritmo de firma; aquí siempre RS256.")
    n = serializers.CharField(help_text="Módulo en base64url.")
    e = serializers.CharField(help_text="Exponente en base64url.")


class JwksSerializer(serializers.Serializer):
    keys = LlaveJwkSerializer(many=True)


class JwksView(APIView):
    """Publica la llave pública de firma. No pide credenciales a propósito.

    Los demás servicios la leen para validar los tokens sin llamarnos en cada
    petición y sin conocer la llave privada.
    """

    authentication_classes: list = []
    permission_classes = [AllowAny]

    # El decorador va en el método y no en la clase: con `operation_id` sobre la
    # clase, drf-spectacular avisa de que el esquema sale roto.
    @extend_schema(
        tags=["autenticacion"],
        operation_id="getJwks",
        summary="Clave pública con la que los demás servicios validan el JWT",
        description=(
            "Se consulta una vez y se guarda en memoria con el `kid` como llave. "
            "La rotación de llaves publica la nueva antes de firmar con ella."
        ),
        responses={200: JwksSerializer},
    )
    def get(self, request):
        return Response({"keys": [settings.JWT_JWK_PUBLICA]})
