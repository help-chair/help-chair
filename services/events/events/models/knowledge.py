"""Auto-respuesta de la regla 2: artículo de la KB entregado al usuario y su encuesta.

Se guarda una copia de la sección de la solución para que el usuario pueda volver a
consultarla aunque el artículo cambie o se archive en la KB. Nunca se guarda el JWT del
usuario: el uso del artículo se reintenta solo cuando el usuario vuelve con su token.
"""

from django.db import models
from django.utils import timezone

from .choices import KbResponseStatus
from .event import Event


class KbAutoResponse(models.Model):
    SURVEY_QUESTION = "¿Te sirvió esta solución?"

    event = models.OneToOneField(Event, on_delete=models.PROTECT, related_name="kb_response")
    article_ref = models.CharField(max_length=64)
    article_title = models.CharField(max_length=200)
    author_ref = models.CharField(max_length=64, blank=True, default="")
    solution = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=KbResponseStatus.choices,
        default=KbResponseStatus.AWAITING_FEEDBACK,
    )
    responded_at = models.DateTimeField(default=timezone.now)
    survey_expires_at = models.DateTimeField()
    answered_at = models.DateTimeField(null=True, blank=True)
    usage_registered_at = models.DateTimeField(null=True, blank=True)
    usage_error = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        db_table = "event_kb_response"
        indexes = [
            models.Index(fields=["status", "survey_expires_at"], name="ix_kb_response_status"),
        ]

    def __str__(self) -> str:
        return f"{self.event_id} -> KB {self.article_ref} [{self.status}]"

    @property
    def resolved(self) -> bool | None:
        return {
            KbResponseStatus.RESOLVED: True,
            KbResponseStatus.NOT_RESOLVED: False,
        }.get(self.status)

    @property
    def usage_registered(self) -> bool:
        return self.usage_registered_at is not None
