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

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Listados paginados desde v0 para no romper el contrato después
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Help Chair - incidents",
    "DESCRIPTION": (
        "Gestión de Incidencias (ITIL v4 · Incident Management) de Help Chair. "
        "**Borrador v0**: puede cambiar durante la Fase 2 y se congela como v1 al cerrarla. "
        "Pendiente para la Fase 2: autenticación con JWT de Accesos, cálculo del SLA, "
        "historial de cambios y mensajes por el broker."
    ),
    "VERSION": "0.1.0",
    "SERVERS": [{"url": "http://localhost:8004", "description": "Local"}],
    "SCHEMA_PATH_PREFIX": "/api/incidents/v1",
    "SERVE_INCLUDE_SCHEMA": False,
}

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

# Micro-mensajería Incidents <-> Problems (Issue #506).
EMPRESA_ID = env("EMPRESA_ID", default="empresa-demo").strip()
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
