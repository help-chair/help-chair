"""Ajustes del servicio incidents. Todo se configura por variables de entorno."""

import sys
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# Lee .env si existe (solo desarrollo local). En contenedores se usan variables reales.
environ.Env.read_env(BASE_DIR / ".env")

SERVICE_NAME = env("SERVICE_NAME", default="incidents")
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
    "drf_spectacular",
    "core",
    "incidents",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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

# Autenticación con el JWT de Accesos (incidents/authentication.py). Incidencias solo verifica:
# clave pública fija (JWT_PUBLIC_KEY) o el JWKS que publica Accesos (JWT_JWKS_URL).
EMPRESA_ID = env("EMPRESA_ID", default="empresa-demo").strip()
JWT_PUBLIC_KEY = env("JWT_PUBLIC_KEY", default="").replace("\\n", "\n")
JWT_JWKS_URL = env("JWT_JWKS_URL", default="").strip()
if JWT_PUBLIC_KEY and JWT_JWKS_URL:
    raise ImproperlyConfigured("Configura JWT_PUBLIC_KEY o JWT_JWKS_URL, no ambos.")
JWT_ALGORITHM = env("JWT_ALGORITHM", default="RS256").strip().upper()
# Por omisión el JWT se exige en cuanto hay una clave con la que verificarlo.
# Vacío cuenta como «no definido» (p. ej. copiado de .env.example).
_jwt_flag = env("JWT_AUTH_ENABLED", default="").strip().lower()
JWT_AUTH_ENABLED = (
    _jwt_flag in {"1", "true", "yes", "on"} if _jwt_flag else bool(JWT_PUBLIC_KEY or JWT_JWKS_URL)
)
if JWT_AUTH_ENABLED and not (JWT_PUBLIC_KEY or JWT_JWKS_URL):
    raise ImproperlyConfigured("JWT_AUTH_ENABLED requiere JWT_JWKS_URL o JWT_PUBLIC_KEY.")
SIMPLE_JWT = {
    "ALGORITHM": JWT_ALGORITHM,
    "VERIFYING_KEY": JWT_PUBLIC_KEY or None,
    "JWK_URL": JWT_JWKS_URL or None,
    "ISSUER": env("JWT_ISSUER", default="help-chair-access"),
    "USER_ID_CLAIM": "sub",
    "TOKEN_TYPE_CLAIM": None,
    "LEEWAY": 30,
}

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": ["incidents.authentication.AccessJWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["incidents.authentication.IncidentsPermission"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "incidents.errors.exception_handler",
    "UNAUTHENTICATED_USER": None,
    # Listados paginados desde v0 para no romper el contrato después
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Help Chair - incidents",
    "DESCRIPTION": (
        "Gestión de Incidencias (ITIL v4 · Incident Management) de Help Chair. "
        "Registra incidentes, calcula su prioridad (impacto × urgencia) y su SLA, los asigna, "
        "escala (manual o por SLA vencido) y lleva su ciclo de vida hasta el cierre con "
        "encuesta de satisfacción. Todas las rutas exigen el JWT de Accesos (Bearer) con los "
        "permisos `tickets:ver`, `tickets:atender` o `tickets:escalar` según la operación."
    ),
    "VERSION": "1.0.0",
    "SERVERS": [{"url": "http://localhost:8004", "description": "Local"}],
    "SCHEMA_PATH_PREFIX": "/api/incidents/v1",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "incidents.schema.add_error_responses",
    ],
    "ENUM_NAME_OVERRIDES": {
        "IncidentStatusEnum": "incidents.models.Status",
        "SlaStatusEnum": "incidents.sla.SlaState",
        "SupportLevelEnum": "incidents.models.SupportLevel",
    },
}

# SLA de resolución (incidents/sla.py): horas por prioridad, 24×7.
INCIDENT_SLA_HOURS = env("INCIDENT_SLA_HOURS", default="P1=4,P2=8,P3=24,P4=72")
# SLA de atención (primera respuesta) en minutos por prioridad.
INCIDENT_SLA_RESPONSE_MINUTES = env(
    "INCIDENT_SLA_RESPONSE_MINUTES", default="P1=15,P2=60,P3=240,P4=480"
)
# Con menos de este porcentaje del SLA restante, el incidente pasa a «por vencer» y se avisa.
INCIDENT_SLA_WARNING_PERCENT = env.int("INCIDENT_SLA_WARNING_PERCENT", default=25)
# Escalar un nivel automáticamente cuando el SLA vence (Fase 4).
INCIDENT_SLA_AUTO_ESCALATE = env.bool("INCIDENT_SLA_AUTO_ESCALATE", default=True)

# Notificaciones por correo (incidents/notifications.py). Mailpit en local y testing.
INCIDENT_NOTIFICATIONS_ENABLED = env.bool("INCIDENT_NOTIFICATIONS_ENABLED", default=True)
INCIDENT_ALERT_EMAILS = env.list("INCIDENT_ALERT_EMAILS", default=[])
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=1025)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=10)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Help Chair <no-reply@help-chair.com>")
# Sin servidor SMTP los correos se escriben en el log (nunca se pierden en silencio).
EMAIL_BACKEND = env(
    "EMAIL_BACKEND",
    default=(
        "django.core.mail.backends.smtp.EmailBackend"
        if EMAIL_HOST
        else "django.core.mail.backends.console.EmailBackend"
    ),
)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "config.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {
        "handlers": ["console"],
        "level": env("LOG_LEVEL", default="INFO").upper(),
    },
}

# Micro-mensajería Incidents <-> Problems (Issue #506). La empresa (EMPRESA_ID) va arriba.
BROKER_URL = env("BROKER_URL", default="")
INCIDENT_OUTBOX_SUBJECT = env("INCIDENT_OUTBOX_SUBJECT", default="incidents.incident.observed")
INCIDENT_OUTBOX_STREAM = env("INCIDENT_OUTBOX_STREAM", default="INCIDENTS")
INCIDENT_OUTBOX_STREAM_MAX_AGE_DAYS = env.int("INCIDENT_OUTBOX_STREAM_MAX_AGE_DAYS", default=7)
INCIDENT_OUTBOX_PUBLISH_TIMEOUT_SECONDS = env.float(
    "INCIDENT_OUTBOX_PUBLISH_TIMEOUT_SECONDS", default=5.0
)
INCIDENT_OUTBOX_BATCH_SIZE = env.int("INCIDENT_OUTBOX_BATCH_SIZE", default=50)
INCIDENT_OUTBOX_MAX_ATTEMPTS = env.int("INCIDENT_OUTBOX_MAX_ATTEMPTS", default=10)
INCIDENT_OUTBOX_BACKOFF_BASE_SECONDS = env.int("INCIDENT_OUTBOX_BACKOFF_BASE_SECONDS", default=5)
INCIDENT_OUTBOX_BACKOFF_MAX_SECONDS = env.int("INCIDENT_OUTBOX_BACKOFF_MAX_SECONDS", default=900)
INCIDENT_OUTBOX_LEASE_SECONDS = env.int("INCIDENT_OUTBOX_LEASE_SECONDS", default=60)

# Consumidor de Events por NATS JetStream.
INCIDENT_EVENTS_STREAM = env("INCIDENT_EVENTS_STREAM", default="EVENTS")
INCIDENT_EVENTS_SUBJECT = env("INCIDENT_EVENTS_SUBJECT", default="events.routed.incidents")
INCIDENT_EVENTS_DURABLE = env("INCIDENT_EVENTS_DURABLE", default="incidents-events-v1")
INCIDENT_EVENTS_BATCH_SIZE = env.int("INCIDENT_EVENTS_BATCH_SIZE", default=20)
INCIDENT_EVENTS_FETCH_TIMEOUT_SECONDS = env.float(
    "INCIDENT_EVENTS_FETCH_TIMEOUT_SECONDS", default=5.0
)
