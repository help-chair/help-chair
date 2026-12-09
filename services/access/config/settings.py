"""Ajustes del servicio access. Todo se configura por variables de entorno."""

import sys
from datetime import timedelta
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

from config import llaves

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# Lee .env si existe (solo desarrollo local). En contenedores se usan variables reales.
environ.Env.read_env(BASE_DIR / ".env")

SERVICE_NAME = env("SERVICE_NAME", default="access")
DEBUG = env.bool("DEBUG", default=False)

SECRET_KEY = env("SECRET_KEY", default="")
if not SECRET_KEY:
    if DEBUG or "pytest" in sys.modules:
        SECRET_KEY = "insecure-dev-key-solo-para-desarrollo"
    else:
        raise ImproperlyConfigured("Define SECRET_KEY (ver .env.example).")

# El gateway de Plataforma es quien filtra el dominio; en K8s las sondas usan la IP del pod.
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["*"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    # Guarda los refrescos revocados: sin esto, /logout no podría revocar nada.
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.security.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

# Base de datos propia del servicio (database per service).
# Sin DATABASE_URL se usa SQLite: permite `make test` sin levantar PostgreSQL.
# Un DATABASE_URL vacío (p. ej. copiado de .env.example) cuenta como "no definido".
DATABASE_URL = env("DATABASE_URL", default="") or f"sqlite:///{BASE_DIR / 'db.sqlite3'}"
DATABASES = {"default": env.db_url_config(DATABASE_URL)}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    # Forma de error del contrato: {codigo, detalle, campos}.
    "EXCEPTION_HANDLER": "core.errors.manejador_de_errores",
}

# Empresa dueña de este stack. Cada empresa corre su propio stack con su propia
# base de datos, así que la empresa es configuración del despliegue y no una
# tabla que haya que arrastrar en cada modelo.
EMPRESA_ID = env("EMPRESA_ID", default="empresa-demo")

# Resolución de empresa por dominio de correo (#193).
# Se empareja con `POST /api/public/v1/lookup` del gateway de Plataforma.
# Si GATEWAY_URL está vacío, usa EMPRESA_DOMINIOS (si se define) o EMPRESA_ID
# como respaldo para desarrollo local y pruebas aisladas.
GATEWAY_URL = env("GATEWAY_URL", default="")
GATEWAY_TIMEOUT_SEGUNDOS = env.float("GATEWAY_TIMEOUT_SEGUNDOS", default=3.0)
EMPRESA_DOMINIOS = env.list("EMPRESA_DOMINIOS", default=[])

# El token se firma con RS256 para que los demás servicios validen con la llave
# pública y nadie más pueda fabricar tokens. Ver config/llaves.py.
JWT_LLAVE_PRIVADA = llaves.cargar_llave_privada(
    env("JWT_PRIVATE_KEY", default=""),
    es_desarrollo=DEBUG or "pytest" in sys.modules,
    ruta_de_desarrollo=BASE_DIR / "build" / "jwt-dev.pem",
)
JWT_LLAVE_PUBLICA = llaves.llave_publica(JWT_LLAVE_PRIVADA)
JWT_JWK_PUBLICA = llaves.jwk_publica(JWT_LLAVE_PRIVADA)
JWT_KID = JWT_JWK_PUBLICA["kid"]

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("ACCESS_TOKEN_MINUTOS", default=15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("REFRESH_TOKEN_DIAS", default=1)),
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": llaves.ALGORITMO,
    "SIGNING_KEY": JWT_LLAVE_PRIVADA,
    "VERIFYING_KEY": JWT_LLAVE_PUBLICA,
    # El contrato nombra `sub` al identificador del usuario y pide `iss`.
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "sub",
    "ISSUER": env("JWT_ISSUER", default="help-chair-access"),
}

# Cookie httpOnly para el token de refresco (#195).
# Mantiene respaldo en el cuerpo JSON para compatibilidad con v1.
# `REFRESH_COOKIE_DOMAIN` vacío deja la cookie acotada al subdominio exacto
# de la empresa (`empresaN.help-chair.com`) para que el gateway/ingress la pase
# sin exponerla a subdominios de otras empresas.
REFRESH_COOKIE_NAME = env("REFRESH_COOKIE_NAME", default="hc_refresh")
CSRF_COOKIE_NAME_ACCESS = env("CSRF_COOKIE_NAME_ACCESS", default="hc_csrf")
REFRESH_COOKIE_PATH = env("REFRESH_COOKIE_PATH", default="/api/access/v1")
REFRESH_COOKIE_DOMAIN = env("REFRESH_COOKIE_DOMAIN", default="") or None
REFRESH_COOKIE_SAMESITE = env("REFRESH_COOKIE_SAMESITE", default="Lax")
REFRESH_COOKIE_SECURE = env.bool("REFRESH_COOKIE_SECURE", default=not DEBUG)
CSRF_HEADER_NAME_ACCESS = "HTTP_X_CSRF_TOKEN"

# Broker de mensajes (NATS). Lo usa `manage.py publicar_eventos` para vaciar la
# bandeja de salida; el servicio nunca lo toca al atender una petición.
BROKER_URL = env("BROKER_URL", default="")

# Modelo de usuario propio: se identifica por correo, como dice el contrato.
AUTH_USER_MODEL = "core.Usuario"

# Intentos fallidos de inicio de sesión antes de bloquear la cuenta.
INTENTOS_ANTES_DE_BLOQUEAR = env.int("INTENTOS_ANTES_DE_BLOQUEAR", default=3)

# Activación de cuentas. El enlace lleva un token de un solo uso; el servicio
# guarda solo su hash, así que ni leyendo la base se puede reconstruir.
ACTIVACION_VIGENCIA_HORAS = env.int("ACTIVACION_VIGENCIA_HORAS", default=72)
LONGITUD_MINIMA_CONTRASENA = 12
LONGITUD_MAXIMA_CONTRASENA = 128

# Correo electrónico (Mailpit en testing: EMAIL_HOST=mailpit, EMAIL_PORT=1025).
# Si EMAIL_HOST queda vacío, el servicio opera en modo "sin SMTP" y devuelve el
# enlace de activación una sola vez en la respuesta de invitación.
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
# Sin tope, un SMTP inalcanzable deja colgada la petición de invitación.
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=10)
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.locmem.EmailBackend"
)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default=f"noreply@{EMPRESA_ID}.help-chair.com")
FRONTEND_URL = env("FRONTEND_URL", default="")
# Con True, la invitación devuelve además el enlace de activación (un solo uso) para que el
# administrador pueda copiarlo aunque el correo no llegue (p. ej. buzón de pruebas Mailpit).
INVITACION_DEVOLVER_ENLACE = env.bool("INVITACION_DEVOLVER_ENLACE", default=False)
# Cuenta técnica que usa Eventos para hablar con Accesos: no se puede eliminar desde la API.
SERVICE_ACCOUNT_EMAIL = env("SERVICE_ACCOUNT_EMAIL", default="")

# Secreto compartido con el aprovisionador para /internal/v1/bootstrap-admin.
# Vacío a propósito: sin token configurado el endpoint rechaza todo, en vez de
# quedar abierto. El stack real lo inyecta como variable de entorno.
PROVISIONER_TOKEN = env("PROVISIONER_TOKEN", default="")

SPECTACULAR_SETTINGS = {
    "TITLE": "Help Chair - access",
    "DESCRIPTION": "API del servicio access (contrato en contracts/access/).",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "config.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO").upper()},
}
