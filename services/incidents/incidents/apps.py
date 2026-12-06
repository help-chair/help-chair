from django.apps import AppConfig


class IncidentsConfig(AppConfig):
    name = "incidents"
    verbose_name = "Gestión de Incidencias"

    def ready(self):
        from .outbox import signals  # noqa: F401
