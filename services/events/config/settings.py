"""Ajustes del servicio events. Todo se configura por variables de entorno."""

import sys
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# Lee .env si existe (solo desarrollo local). En contenedores se usan variables reales.
environ.Env.read_env(BASE_DIR / ".env")

SERVICE_NAME = env("SERVICE_NAME", default="events")
DEBUG = env.bool("DEBUG", default=False)


def validate_production_hosts(debug, allowed_hosts):
    if not debug and (not allowed_hosts or "*" in allowed_hosts):
        raise ImproperlyConfigured(
            "ALLOWED_HOSTS debe contener hosts explícitos cuando DEBUG=False."
        )


def validate_occurrence_retention(retention_days, default_window_days):
    """La retención de ocurrencias (0 = sin límite) debe cubrir la ventana de recurrencia."""
    if retention_days < 0:
        raise ImproperlyConfigured("EVENT_OCCURRENCE_RETENTION_DAYS no puede ser negativo.")
    if retention_days and default_window_days > retention_days:
        raise ImproperlyConfigured(
            "EVENT_WINDOW_DAYS_DEFAULT no puede ser mayor que EVENT_OCCURRENCE_RETENTION_DAYS."
        )


SECRET_KEY = env("SECRET_KEY", default="")
if not SECRET_KEY:
    if DEBUG or "pytest" in sys.modules:
        SECRET_KEY = "insecure-dev-key-solo-para-desarrollo"
    else:
        raise ImproperlyConfigured("Define SECRET_KEY (ver .env.example).")

# El gateway de Plataforma es quien filtra el dominio; en K8s las sondas usan la IP del pod.
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["*"])
if "pytest" not in sys.modules:
    validate_production_hosts(DEBUG, ALLOWED_HOSTS)

DATA_UPLOAD_MAX_MEMORY_SIZE = env.int("DATA_UPLOAD_MAX_MEMORY_SIZE", default=262144)
EVENT_PAYLOAD_MAX_BYTES = env.int("EVENT_PAYLOAD_MAX_BYTES", default=65536)
EVENT_MESSAGE_MAX_LENGTH = env.int("EVENT_MESSAGE_MAX_LENGTH", default=10000)
if min(DATA_UPLOAD_MAX_MEMORY_SIZE, EVENT_PAYLOAD_MAX_BYTES, EVENT_MESSAGE_MAX_LENGTH) <= 0:
    raise ImproperlyConfigured("Los límites de tamaño de Events deben ser mayores que cero.")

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
    "events",
]

MIDDLEWARE = [
    "config.correlation_middleware.CorrelationIdMiddleware",
    "config.middleware.APIErrorResponseMiddleware",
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
    # La frontera de confianza es el gateway; las llamadas internas llegan ya filtradas.
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "EXCEPTION_HANDLER": "events.exceptions.custom_exception_handler",
}

JWT_PUBLIC_KEY = env("JWT_PUBLIC_KEY", default="").replace("\\n", "\n")
JWT_JWKS_URL = env("JWT_JWKS_URL", default="").strip()
if JWT_PUBLIC_KEY and JWT_JWKS_URL:
    raise ImproperlyConfigured("Configura JWT_PUBLIC_KEY o JWT_JWKS_URL, no ambos.")
JWT_ALGORITHM = env("JWT_ALGORITHM", default="RS256").strip().upper()
if JWT_ALGORITHM not in {
    "RS256",
    "RS384",
    "RS512",
    "PS256",
    "PS384",
    "PS512",
    "ES256",
    "ES384",
    "ES512",
}:
    raise ImproperlyConfigured(
        "JWT_ALGORITHM debe ser asimétrico (RS*, PS* o ES*): Eventos solo verifica con la "
        "clave pública de Accesos."
    )
EMPRESA_ID = env("EMPRESA_ID", default="").strip()

SIMPLE_JWT = {
    "ALGORITHM": JWT_ALGORITHM,
    "VERIFYING_KEY": JWT_PUBLIC_KEY,
    "JWK_URL": JWT_JWKS_URL or None,
    "USER_ID_CLAIM": "sub",
    "ISSUER": env("JWT_ISSUER", default="help-chair-access"),
    "AUTH_HEADER_TYPES": ("Bearer",),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Help-Chair Events Service API (Contrato v1.3)",
    "DESCRIPTION": (
        "API de Eventos v1.3 para registro, consulta, clasificación, asignación y configuración "
        "del catálogo de servicios, la matriz de prioridad, las políticas de SLA y de "
        "recurrencia y las fuentes de eventos. Las operaciones de gestión requieren JWT Bearer "
        "de Accesos y el permiso funcional correspondiente. Las lecturas de configuración "
        "requieren un JWT de cualquier rol y su escritura el permiso empresa:configurar. El "
        "registro de eventos permite acceso anónimo, JWT opcional o la clave de API de una "
        "fuente en la cabecera X-API-Key.\n\n"
        "Política de versiones: dentro de v1 solo se agregan rutas, campos opcionales o valores "
        "nuevos; ningún cambio es incompatible. Un cambio incompatible requiere una v2."
    ),
    "VERSION": "1.3.0",
    "SERVERS": [
        {"url": "/api/events/v1", "description": "API Gateway (externo)"},
        {"url": "/api/v1", "description": "Servicio directo (interno)"},
    ],
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "SCHEMA_PATH_PREFIX_TRIM": True,
    "SECURITY": [{"bearerAuth": []}, {"apiKeyAuth": []}],
    "APPEND_COMPONENTS": {
        "securitySchemes": {
            "bearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
            },
            "apiKeyAuth": {
                "type": "apiKey",
                "in": "header",
                "name": "X-API-Key",
            },
        }
    },
    "SERVE_INCLUDE_SCHEMA": False,
    "POSTPROCESSING_HOOKS": ["events.serializers.contract_required_postprocessing"],
    # El PATCH usa el mismo componente (EventUpdate) que el contrato, no "PatchedEventUpdate".
    "COMPONENT_SPLIT_PATCH": False,
    "PREPROCESSING_HOOKS": ["events.schema_hooks.drop_gateway_prefix"],
}

# Prioridad de respaldo para eventos asignados sin una política aplicable.
EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY = env("EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY", default="P3")

# --- Clasificación y vigilancia de eventos (reglas 1 y 3) ---
# Clave del payload donde las fuentes mandan su severidad (info, warning, error...).
EVENT_SEVERITY_KEY = env("EVENT_SEVERITY_KEY", default="severity")
# Umbral de recurrencia por defecto (N veces en T días) cuando no hay una RecurrencePolicy.
EVENT_RECURRENCE_DEFAULT = {
    "threshold_count": env.int("EVENT_THRESHOLD_DEFAULT", default=3),
    "window_days": env.int("EVENT_WINDOW_DAYS_DEFAULT", default=7),
}
EVENT_OCCURRENCE_RETENTION_DAYS = env.int("EVENT_OCCURRENCE_RETENTION_DAYS", default=90)
validate_occurrence_retention(
    EVENT_OCCURRENCE_RETENTION_DAYS, EVENT_RECURRENCE_DEFAULT["window_days"]
)
# --- Publicación al broker (outbox + NATS JetStream, docs/outbox.md) ---
# Vacío = los mensajes se acumulan en outbox_message y `publish_outbox` falla avisando.
BROKER_URL = env("BROKER_URL", default="")
OUTBOX_STREAM = env("OUTBOX_STREAM", default="EVENTS")
OUTBOX_STREAM_MAX_AGE_DAYS = env.int("OUTBOX_STREAM_MAX_AGE_DAYS", default=7)
OUTBOX_PUBLISH_TIMEOUT_SECONDS = env.float("OUTBOX_PUBLISH_TIMEOUT_SECONDS", default=5.0)
OUTBOX_BATCH_SIZE = env.int("OUTBOX_BATCH_SIZE", default=50)
OUTBOX_MAX_ATTEMPTS = env.int("OUTBOX_MAX_ATTEMPTS", default=10)
OUTBOX_BACKOFF_BASE_SECONDS = env.int("OUTBOX_BACKOFF_BASE_SECONDS", default=5)
OUTBOX_BACKOFF_MAX_SECONDS = env.int("OUTBOX_BACKOFF_MAX_SECONDS", default=900)
OUTBOX_POLL_INTERVAL_SECONDS = env.float("OUTBOX_POLL_INTERVAL_SECONDS", default=2.0)
# Transporte: `jetstream` (por omisión) o `http` (plan B: POST síncrono, misma interfaz).
OUTBOX_TRANSPORT = env("OUTBOX_TRANSPORT", default="jetstream")
# Plan B: `patrón=url1,url2;patrón=url3` (comodines de NATS en el patrón). Ver docs/outbox.md.
OUTBOX_HTTP_ROUTES = env("OUTBOX_HTTP_ROUTES", default="")
OUTBOX_HTTP_TOKEN = env("OUTBOX_HTTP_TOKEN", default="")

# --- Consumidor de eventos de Accesos ---
LOGIN_FAILED_THRESHOLD = env.int("LOGIN_FAILED_THRESHOLD", default=5)
LOGIN_FAILED_WINDOW_SECONDS = env.int("LOGIN_FAILED_WINDOW_SECONDS", default=300)
ACCESS_EVENTS_STREAM = env("ACCESS_EVENTS_STREAM", default="ACCESS")
ACCESS_EVENTS_SUBJECT = env("ACCESS_EVENTS_SUBJECT", default="access.>")
ACCESS_EVENTS_DURABLE = env("ACCESS_EVENTS_DURABLE", default="events-access-v1")
ACCESS_EVENTS_BATCH_SIZE = env.int("ACCESS_EVENTS_BATCH_SIZE", default=20)
ACCESS_EVENTS_FETCH_TIMEOUT_SECONDS = env.float("ACCESS_EVENTS_FETCH_TIMEOUT_SECONDS", default=5.0)

# --- Deduplicación ---
# Etapa 1 (siempre): misma huella normalizada. Etapa 2 (opcional): similitud Jaro-Winkler.
EVENT_FUZZY_ENABLED = env.bool("EVENT_FUZZY_ENABLED", default=False)
EVENT_FUZZY_THRESHOLD = env.float("EVENT_FUZZY_THRESHOLD", default=0.95)
EVENT_FUZZY_TOKEN_THRESHOLD = env.float("EVENT_FUZZY_TOKEN_THRESHOLD", default=0.88)
EVENT_FUZZY_MAX_DIFF_TOKENS = env.int("EVENT_FUZZY_MAX_DIFF_TOKENS", default=1)
EVENT_FUZZY_MIN_LENGTH = env.int("EVENT_FUZZY_MIN_LENGTH", default=20)
EVENT_FUZZY_MAX_CANDIDATES = env.int("EVENT_FUZZY_MAX_CANDIDATES", default=50)
EVENT_FUZZY_TYPES = env.list("EVENT_FUZZY_TYPES", default=["WARNING", "INFORMATION"])
# True: también enmascara números cortos al normalizar (más fusiones, más riesgo de over-merge).
EVENT_MASK_SHORT_NUMBERS = env.bool("EVENT_MASK_SHORT_NUMBERS", default=False)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "config.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO").upper()},
}


DESTINATION_URLS = {
    "ACCESS": env("ACCESS_URL", default=""),
    "INCIDENTS": env("INCIDENTS_URL", default=""),
    "PROBLEMS": env("PROBLEMS_URL", default=""),
}
DESTINATION_TIMEOUT = env.float("DESTINATION_TIMEOUT", default=5.0)
DESTINATION_RETRIES = env.int("DESTINATION_RETRIES", default=2)
DESTINATION_BACKOFF = env.float("DESTINATION_BACKOFF", default=0.5)
ROUTING_MAX_ATTEMPTS = env.int("ROUTING_MAX_ATTEMPTS", default=5)
# inline: envía al registrar · deferred: solo registra y envía `retry_routing` · off: no enruta
ROUTING_DISPATCH_MODE = env("ROUTING_DISPATCH_MODE", default="deferred")
ROUTING_RETRY_DELAY = env.int("ROUTING_RETRY_DELAY", default=30)  # segundos entre intentos
# JWT de servicio: fijo (pruebas) o cuenta de servicio en Accesos. Nunca en el repo.
SERVICE_JWT = env("SERVICE_JWT", default="")
SERVICE_ACCOUNT_EMAIL = env("SERVICE_ACCOUNT_EMAIL", default="")
SERVICE_ACCOUNT_PASSWORD = env("SERVICE_ACCOUNT_PASSWORD", default="")

# --- Regla 2: auto-respuesta con la Base de Conocimiento (USE_REAL_KB=false: no se consulta) ---
USE_REAL_KB = env.bool("USE_REAL_KB", default=False)
KNOWLEDGE_URL = env("KNOWLEDGE_URL", default="")
KB_TIMEOUT_SECONDS = env.float("KB_TIMEOUT_SECONDS", default=2.0)
KB_EASY_PRIORITIES = env.list("KB_EASY_PRIORITIES", default=["P3", "P4"])
KB_SURVEY_TIMEOUT_HOURS = env.int("KB_SURVEY_TIMEOUT_HOURS", default=48)
