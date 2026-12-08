"""Modelos para mensajería asíncrona del microservicio Incidents.

Implementa el patrón Outbox para garantizar entrega confiable de mensajes
sin depender de una transacción distribuida entre la base de datos y el broker.
"""

import uuid

from django.db import models
from django.utils import timezone


class OutboxStatus(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    PUBLISHED = "PUBLISHED", "Publicado"
    FAILED = "FAILED", "Fallido"


class OutboxMessage(models.Model):
    """Mensaje pendiente de publicación en el broker de mensajes.

    El patrón Outbox garantiza que el registro del incidente y el mensaje
    de notificación se escriban atómicamente en la misma transacción de BD.
    Un proceso separado publica los mensajes pendientes y los marca como
    enviados una vez confirmada la entrega.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message_type = models.CharField(
        "tipo de mensaje",
        max_length=100,
        help_text="Tipo del mensaje, ej: incident.observed",
    )
    subject = models.CharField(
        "subject de NATS",
        max_length=200,
        help_text="Subject JetStream al que se publica el mensaje.",
    )
    aggregate_id = models.CharField(
        "entidad asociada",
        max_length=64,
        help_text="Referencia estable de la entidad que originó el mensaje.",
    )
    status = models.CharField(
        "estado",
        max_length=20,
        choices=OutboxStatus.choices,
        default=OutboxStatus.PENDING,
        db_index=True,
    )
    origin = models.CharField(
        "origen",
        max_length=50,
        default="incidents",
        help_text="Servicio que publica el mensaje.",
    )
    version = models.PositiveIntegerField(
        "versión del esquema",
        default=1,
        help_text="Versión del esquema del payload.",
    )
    timestamp = models.DateTimeField(
        "momento de publicación",
        default=timezone.now,
        help_text="Momento en que se publicó el mensaje (UTC, ISO 8601).",
    )
    occurred_at = models.DateTimeField(
        "momento del hecho",
        help_text="Momento en que ocurrió el hecho que originó el mensaje (UTC).",
    )
    correlation_id = models.UUIDField(
        "identificador de correlación",
        null=True,
        blank=True,
        help_text="Identificador opcional para trazar una cadena de mensajes.",
    )
    payload = models.JSONField(
        "carga útil",
        help_text="Contenido del mensaje; su forma depende del type.",
    )
    published_at = models.DateTimeField(
        "publicado en",
        null=True,
        blank=True,
        help_text="Momento en que se confirmó la entrega al broker.",
    )
    publish_attempts = models.PositiveIntegerField(
        "intentos de publicación",
        default=0,
        help_text="Número de intentos de publicación realizados.",
    )
    last_error = models.TextField("último error", blank=True, default="")
    next_attempt_at = models.DateTimeField(
        "próximo intento",
        default=timezone.now,
        db_index=True,
    )
    created_at = models.DateTimeField("creado", default=timezone.now)
    lease_owner = models.UUIDField(
        "dueño de reclamación",
        null=True,
        blank=True,
        help_text="Identificador del publicador que reclamó temporalmente el mensaje.",
    )
    leased_until = models.DateTimeField(
        "reclamación válida hasta",
        null=True,
        blank=True,
        db_index=True,
        help_text="Expiración del lease para recuperar mensajes abandonados.",
    )

    class Meta:
        verbose_name = "mensaje del buzón de salida"
        verbose_name_plural = "mensajes del buzón de salida"
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["-timestamp"]),
            models.Index(fields=["published_at"]),
            models.Index(fields=["status", "next_attempt_at", "leased_until"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["aggregate_id", "message_type"],
                name="outbox_unique_incident_observation",
            )
        ]

    def __str__(self) -> str:
        return f"{self.origin}.{self.message_type} ({self.id})"


class ProcessedEvent(models.Model):
    """Registro de eventos de Events ya procesados por Incidents.

    Permite evitar la creación de incidencias duplicadas cuando el mismo
    evento se recibe más de una vez (at-least-once delivery del broker).
    """

    source_event_id = models.CharField(
        "ID del evento de origen",
        max_length=64,
        unique=True,
        help_text="ID del evento en el servicio de Events.",
    )
    processed_at = models.DateTimeField(
        "procesado en",
        default=timezone.now,
        help_text="Momento en que se procesó el evento.",
    )
    incident_id = models.PositiveBigIntegerField(
        "ID del incidente creado",
        null=True,
        blank=True,
        help_text="ID del incidente creado a partir de este evento, si corresponde.",
    )

    class Meta:
        verbose_name = "evento procesado"
        verbose_name_plural = "eventos procesados"
        indexes = [
            models.Index(fields=["source_event_id"]),
        ]

    def __str__(self) -> str:
        return f"Evento {self.source_event_id} procesado ({self.processed_at})"


class ReceivedEvent(models.Model):
    """Envelope recibido por Incidents y protegido por su UUID de mensaje."""

    message_id = models.UUIDField(
        "ID del envelope",
        unique=True,
        help_text="UUID de message.id del envelope recibido.",
    )
    source_event_id = models.CharField(
        "ID del evento de origen",
        max_length=64,
        help_text="ID de payload.event_id del envelope recibido.",
    )
    incident_id = models.PositiveBigIntegerField(
        "ID del incidente",
        help_text="Incidente creado a partir del envelope.",
    )
    payload_hash = models.CharField(
        "hash del envelope",
        max_length=64,
        help_text="SHA-256 del envelope canónico recibido.",
    )
    received_at = models.DateTimeField(
        "recibido en",
        default=timezone.now,
    )

    class Meta:
        verbose_name = "envelope recibido"
        verbose_name_plural = "envelopes recibidos"
        indexes = [
            models.Index(fields=["source_event_id"]),
            models.Index(fields=["message_id"]),
        ]

    def __str__(self) -> str:
        return f"Envelope {self.message_id} ({self.source_event_id})"


class PublishedMessage(models.Model):
    """Registro de mensajes publicados exitosamente al broker.

    Permite detectar publicaciones duplicadas del mismo mensaje outbox.
    """

    outbox_message = models.ForeignKey(
        OutboxMessage,
        on_delete=models.CASCADE,
        related_name="published_records",
        verbose_name="mensaje del buzón",
    )
    published_at = models.DateTimeField(
        "publicado en",
        default=timezone.now,
    )

    class Meta:
        verbose_name = "mensaje publicado"
        verbose_name_plural = "mensajes publicados"
        unique_together = [("outbox_message",)]
        indexes = [
            models.Index(fields=["outbox_message"]),
        ]

    def __str__(self) -> str:
        return f"Publicado {self.outbox_message.id} en {self.published_at}"
