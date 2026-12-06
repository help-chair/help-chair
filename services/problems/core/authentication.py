"""Activación DRF del validador canónico #381, sin importar su módulo al arrancar."""

from importlib import import_module

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import APIException, AuthenticationFailed

from core.jwks import JwksUnavailable


class IdentityUnavailable(APIException):
    status_code = 503
    error_code = "identidad_no_disponible"
    default_detail = "La verificación de identidad no está disponible."


class ProblemsAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return "Bearer"

    def authenticate(self, request):
        if not get_authorization_header(request):
            return None
        try:
            # SimpleLazyObject fija el contexto al primer uso, sin descargar claves.
            settings.ACCESS_IDENTITY["company"]
            validator = import_module("core.identity").AccessAuthentication()
            return validator.authenticate(request)
        except (ImportError, ImproperlyConfigured, KeyError, TypeError, AttributeError):
            raise IdentityUnavailable() from None
        except AuthenticationFailed as error:
            # #381 normaliza ValueError a 401. Se conserva el marcador interno del
            # transporte sin exponer su contexto, y se diferencia indisponibilidad.
            if isinstance(error.__context__, JwksUnavailable):
                raise IdentityUnavailable() from None
            raise


class ProblemsAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "core.authentication.ProblemsAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
