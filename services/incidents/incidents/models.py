"""Modelo de incidente (issue #119).

Los datos que pertenecen a otros servicios (usuarios de Accesos, servicios y eventos
de Eventos, problemas de Problemas) se guardan como su ID en texto, nunca como llave
foránea: cada servicio tiene su propia base de datos.
"""

from django.db import models
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone

from .priority import Impact, Priority, Urgency, calculate_priority


class Status(models.TextChoices):
    """Estados del ciclo de vida (docs/ARCHITECTURE.md §6)."""

    NEW = "nuevo", "Nuevo"
    ASSIGNED = "asignado", "Asignado"
    IN_PROGRESS = "en_proceso", "En proceso"
    ON_HOLD = "en_espera", "En espera"
    RESOLVED = "resuelto", "Resuelto"
    CLOSED = "cerrado", "Cerrado"
    REJECTED = "rechazado", "Rechazado"
    CANCELLED = "cancelado", "Cancelado"
    REOPENED = "reabierto", "Reabierto"


# Transiciones permitidas: estado actual -> estados a los que puede pasar.
# Cerrado, Rechazado y Cancelado son finales.
TRANSITIONS: dict[str, frozenset[str]] = {
    Status.NEW: frozenset({Status.ASSIGNED, Status.REJECTED, Status.CANCELLED}),
    Status.ASSIGNED: frozenset(
        {Status.IN_PROGRESS, Status.ON_HOLD, Status.REJECTED, Status.CANCELLED}
    ),
    Status.IN_PROGRESS: frozenset({Status.ON_HOLD, Status.RESOLVED, Status.CANCELLED}),
    Status.ON_HOLD: frozenset({Status.IN_PROGRESS, Status.CANCELLED}),
    Status.RESOLVED: frozenset({Status.CLOSED, Status.REOPENED}),
    Status.REOPENED: frozenset({Status.ASSIGNED, Status.IN_PROGRESS}),
    Status.CLOSED: frozenset(),
    Status.REJECTED: frozenset(),
    Status.CANCELLED: frozenset(),
}


class Incident(models.Model):
    title = models.CharField("título", max_length=200)
    description = models.TextField("descripción", blank=True, default="")

    impact = models.CharField("impacto", max_length=10, choices=Impact.choices)
    urgency = models.CharField("urgencia", max_length=10, choices=Urgency.choices)
    priority = models.CharField(
        "prioridad",
        max_length=2,
        choices=Priority.choices,
        editable=False,
        help_text="Se calcula sola con la matriz impacto × urgencia.",
    )
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.NEW)

    # IDs de otros servicios (texto, sin llave foránea)
    affected_service = models.CharField(
        "servicio afectado",
        max_length=100,
        blank=True,
        default="",
        help_text="ID del servicio del catálogo (Eventos).",
    )
    reported_by = models.CharField(
        "reportado por", max_length=64, help_text="ID del usuario que reporta (Accesos)."
    )
    assigned_to = models.CharField(
        "asignado a",
        max_length=64,
        blank=True,
        default="",
        help_text="ID del agente asignado (Accesos). Vacío = sin asignar.",
    )
    assignment_group = models.CharField(
        "grupo",
        max_length=100,
        blank=True,
        default="",
        help_text="Grupo o departamento resolutor (Accesos).",
    )
    source_event_id = models.CharField(
        "evento de origen",
        max_length=64,
        blank=True,
        default="",
        help_text="ID del evento que originó el incidente (Eventos).",
    )
    problem_id = models.CharField(
        "problema relacionado",
        max_length=64,
        blank=True,
        default="",
        help_text="ID del problema asociado (Problemas).",
    )

    sla_due_at = models.DateTimeField(
        "vence SLA",
        null=True,
        blank=True,
        help_text="Fecha objetivo de resolución. Se calculará con el SLA de Eventos (Fase 2).",
    )
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)
    resolved_at = models.DateTimeField("resuelto", null=True, blank=True)
    closed_at = models.DateTimeField("cerrado", null=True, blank=True)

    class Meta:
        verbose_name = "incidente"
        verbose_name_plural = "incidentes"
        ordering = ["priority", "-created_at"]
        indexes = [models.Index(fields=["status", "priority"])]
        constraints = [
            models.UniqueConstraint(
                fields=["source_event_id"],
                condition=~models.Q(source_event_id=""),
                name="incident_unique_nonempty_source_event",
            )
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.title}"

    def save(self, *args, **kwargs):
        # La prioridad nunca se asigna a mano: siempre sale de la matriz.
        self.priority = calculate_priority(self.impact, self.urgency)
        # Marcas de tiempo del ciclo de vida
        if self.status == Status.RESOLVED and self.resolved_at is None:
            self.resolved_at = timezone.now()
        elif self.status == Status.REOPENED:
            self.resolved_at = None
        if self.status == Status.CLOSED and self.closed_at is None:
            self.closed_at = timezone.now()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = {*update_fields, "priority", "resolved_at", "closed_at"}
        super().save(*args, **kwargs)

    @property
    def code(self) -> str:
        """Identificador legible, p. ej. INC-000042."""
        return f"INC-{self.pk:06d}" if self.pk else "INC-nuevo"

    def can_transition_to(self, new_status: str) -> bool:
        return new_status in TRANSITIONS[self.status]


class IncidentHistory(models.Model):
    """Bitácora de cambios de un incidente (quién, qué campo, antes/después, cuándo)."""

    incident = models.ForeignKey(
        Incident,
        on_delete=models.CASCADE,
        related_name="history_entries",
        verbose_name="incidente",
    )
    changed_by = models.CharField(
        "cambiado por",
        max_length=64,
        help_text="ID del usuario (Accesos) que realizó el cambio.",
    )
    field_name = models.CharField("campo", max_length=100)
    old_value = models.TextField("valor anterior", null=True, blank=True)  # noqa: DJ001
    new_value = models.TextField("valor nuevo", null=True, blank=True)  # noqa: DJ001
    changed_at = models.DateTimeField("cambiado en", auto_now_add=True)

    class Meta:
        verbose_name = "entrada de historial"
        verbose_name_plural = "entradas de historial"
        ordering = ["-changed_at", "-id"]
        indexes = [
            models.Index(fields=["incident", "-changed_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.incident.code} · {self.field_name} · {self.changed_at}"


# Campos que se rastrean en el historial de cambios.
TRACKED_FIELDS = [
    "title",
    "description",
    "impact",
    "urgency",
    "status",
    "affected_service",
    "reported_by",
    "assigned_to",
    "assignment_group",
    "source_event_id",
    "problem_id",
    "sla_due_at",
]


@receiver(pre_save, sender=Incident)
def _capture_previous_state(sender, instance, **kwargs):
    """Guarda los valores previos antes de guardar, para comparar después."""
    if instance.pk:
        try:
            previous = Incident.objects.get(pk=instance.pk)
            instance._previous_values = {
                field: getattr(previous, field) for field in TRACKED_FIELDS
            }
        except Incident.DoesNotExist:
            instance._previous_values = {}
    else:
        instance._previous_values = {}


@receiver(post_save, sender=Incident)
def _create_history_entries(sender, instance, created, **kwargs):
    """Crea entradas de historial para cada campo que cambió."""
    if created:
        return

    previous = getattr(instance, "_previous_values", {})
    changed_by = getattr(instance, "_changed_by", "sistema")

    for field in TRACKED_FIELDS:
        old_value = previous.get(field)
        new_value = getattr(instance, field)
        if old_value != new_value:
            IncidentHistory.objects.create(
                incident=instance,
                changed_by=changed_by,
                field_name=field,
                old_value=str(old_value) if old_value is not None else None,
                new_value=str(new_value) if new_value is not None else None,
            )


# Modelos de mensajería asíncrona (Issue #506).
from incidents.messaging.models import (  # noqa: F401, E402
    OutboxMessage,
    ProcessedEvent,
    PublishedMessage,
    ReceivedEvent,
)
