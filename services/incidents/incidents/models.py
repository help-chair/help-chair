"""Modelo de incidente (issues #119, #50, #125 y Fase 3–4).

Los datos que pertenecen a otros servicios (usuarios de Accesos, servicios y eventos
de Eventos, problemas de Problemas) se guardan como su ID en texto, nunca como llave
foránea: cada servicio tiene su propia base de datos.
"""

import re

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from .priority import Impact, Priority, Urgency, calculate_priority
from .sla import SlaSource, local_due_at, response_state, sla_state
from .sla import response_due_at as compute_response_due_at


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

FINAL_STATUSES: frozenset[str] = frozenset({Status.CLOSED, Status.REJECTED, Status.CANCELLED})

# Estados a los que solo se llega explicando el motivo (`status_reason`).
REASON_REQUIRED: frozenset[str] = frozenset({Status.REJECTED, Status.CANCELLED, Status.REOPENED})

# Un incidente resuelto o en estado final ya no se escala.
NOT_ESCALABLE: frozenset[str] = frozenset({Status.RESOLVED, *FINAL_STATUSES})


class SupportLevel(models.IntegerChoices):
    """Nivel de soporte que atiende el incidente. Al escalar sube uno, hasta el 3."""

    L1 = 1, "Nivel 1"
    L2 = 2, "Nivel 2"
    L3 = 3, "Nivel 3"


# El frontend representa el nivel con el grupo resolutor `nivel-1`, `nivel-2` o `nivel-3`.
LEVEL_GROUP = re.compile(r"^nivel-([123])$")


def level_group(level: int) -> str:
    return f"nivel-{level}"


class EscalationError(Exception):
    """El incidente no se puede escalar o el escalamiento no se puede marcar."""


def stack_company() -> str:
    """Empresa del stack (`EMPRESA_ID`): valor por omisión de `Incident.company_id`."""
    return getattr(settings, "EMPRESA_ID", "") or ""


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
    status_reason = models.TextField(
        "motivo del estado",
        blank=True,
        default="",
        help_text="Motivo del último rechazo, cancelación o reapertura.",
    )
    resolution_notes = models.TextField(
        "notas de resolución",
        blank=True,
        default="",
        help_text="Qué se hizo para restablecer el servicio.",
    )
    support_level = models.PositiveSmallIntegerField(
        "nivel de soporte",
        choices=SupportLevel.choices,
        default=SupportLevel.L1,
        help_text="Empieza en 1. Sube al escalar (manual o por SLA vencido).",
    )

    company_id = models.CharField(
        "empresa",
        max_length=64,
        default=stack_company,
        editable=False,
        help_text="Empresa dueña del incidente (claim «empresa» del JWT de Accesos).",
    )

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
    reporter_email = models.EmailField(
        "correo de contacto",
        blank=True,
        default="",
        help_text="Correo al que se avisa el registro y la resolución (opcional).",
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

    # SLA de resolución (incidents/sla.py)
    sla_due_at = models.DateTimeField(
        "vence SLA",
        null=True,
        blank=True,
        help_text="Fecha objetivo de resolución (SLA de Eventos o tabla por prioridad).",
    )
    response_due_at = models.DateTimeField(
        "vence atención",
        null=True,
        blank=True,
        help_text="Fecha límite de la primera respuesta (asignar o sacar de «nuevo»).",
    )
    responded_at = models.DateTimeField("atendido", null=True, blank=True)
    response_breached_at = models.DateTimeField("atención vencida", null=True, blank=True)
    sla_source = models.CharField(
        "origen del SLA", max_length=10, choices=SlaSource.choices, default=SlaSource.LOCAL
    )
    sla_paused_at = models.DateTimeField("SLA en pausa desde", null=True, blank=True)
    sla_paused_seconds = models.PositiveIntegerField("segundos en pausa", default=0)
    sla_warning_sent_at = models.DateTimeField("aviso de SLA enviado", null=True, blank=True)
    sla_breached_at = models.DateTimeField("SLA vencido", null=True, blank=True)

    # default (no auto_now_add) para que el SLA parta exactamente del instante del alta.
    created_at = models.DateTimeField("creado", default=timezone.now, editable=False)
    updated_at = models.DateTimeField("actualizado", auto_now=True)
    resolved_at = models.DateTimeField("resuelto", null=True, blank=True)
    closed_at = models.DateTimeField("cerrado", null=True, blank=True)

    class Meta:
        verbose_name = "incidente"
        verbose_name_plural = "incidentes"
        ordering = ["priority", "-created_at"]
        indexes = [
            models.Index(fields=["company_id", "status", "priority"]),
            models.Index(fields=["status", "priority"]),
            models.Index(fields=["status", "sla_due_at"]),
            models.Index(fields=["reported_by"]),
        ]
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
        now = timezone.now()
        loaded = getattr(self, "_loaded", None)
        # La prioridad nunca se asigna a mano: siempre sale de la matriz.
        self.priority = calculate_priority(self.impact, self.urgency)
        # El grupo `nivel-N` del frontend y el nivel de soporte van siempre juntos.
        if match := LEVEL_GROUP.match(self.assignment_group or ""):
            self.support_level = int(match.group(1))
        self._update_sla(now, loaded)
        # Marcas de tiempo del ciclo de vida
        if self.status == Status.RESOLVED and self.resolved_at is None:
            self.resolved_at = now
        elif self.status == Status.REOPENED:
            self.resolved_at = None
        if self.status == Status.CLOSED and self.closed_at is None:
            self.closed_at = now
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = {
                *update_fields,
                "priority",
                "support_level",
                "resolved_at",
                "closed_at",
                "sla_due_at",
                "sla_paused_at",
                "sla_paused_seconds",
                "sla_warning_sent_at",
                "response_due_at",
                "responded_at",
            }
        super().save(*args, **kwargs)
        self._remember_loaded_state()

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._remember_loaded_state()
        return instance

    def _remember_loaded_state(self) -> None:
        self._loaded = {
            "status": self.status,
            "priority": self.priority,
            "support_level": self.support_level,
        }

    def _update_sla(self, now, loaded) -> None:
        """Calcula la fecha objetivo y pausa/reanuda el reloj en `en_espera`."""
        previous_status = loaded["status"] if loaded else None
        # Pausa y reanudación del reloj
        if self.status == Status.ON_HOLD and self.sla_paused_at is None:
            self.sla_paused_at = now
        elif self.status != Status.ON_HOLD and self.sla_paused_at is not None:
            paused = now - self.sla_paused_at
            self.sla_paused_seconds += int(paused.total_seconds())
            if self.sla_due_at is not None:
                self.sla_due_at += paused
            self.sla_paused_at = None
            self.sla_warning_sent_at = None

        # Primera respuesta: el incidente se asigna o sale de «nuevo».
        if self.responded_at is None and (self.status != Status.NEW or self.assigned_to):
            self.responded_at = now

        if self.sla_source != SlaSource.LOCAL:
            return
        start = self.created_at or now
        priority_changed = bool(loaded) and loaded["priority"] != self.priority
        if self.responded_at is None and (self.response_due_at is None or priority_changed):
            self.response_due_at = compute_response_due_at(start, self.priority)
        if self.sla_due_at is None and (
            previous_status is None or self.status not in NOT_ESCALABLE
        ):
            # Alta nueva, o un incidente anterior al SLA que aún está abierto.
            self.sla_due_at = local_due_at(start, self.priority, self.sla_paused_seconds)
        elif priority_changed and self.status not in NOT_ESCALABLE:
            # Cambió el impacto o la urgencia: la fecha objetivo sale de la prioridad nueva.
            self.sla_due_at = local_due_at(start, self.priority, self.sla_paused_seconds)
            self.sla_warning_sent_at = None

    @property
    def code(self) -> str:
        """Identificador legible, p. ej. INC-000042."""
        return f"INC-{self.pk:06d}" if self.pk else "INC-nuevo"

    @property
    def sla_status(self) -> str:
        return sla_state(self)

    @property
    def response_status(self) -> str:
        return response_state(self)

    def can_transition_to(self, new_status: str) -> bool:
        return new_status in TRANSITIONS[self.status]

    def escalate(self, reason: str, escalated_by: str, *, automatic: bool = False) -> "Escalation":
        """Sube un nivel de soporte y deja registro (issue #50).

        El grupo resolutor pasa a `nivel-N` si estaba vacío o ya era un grupo de nivel; un grupo
        propio de la empresa se respeta.
        """
        if self.status in NOT_ESCALABLE:
            raise EscalationError(f"Un incidente en estado «{self.status}» no se puede escalar.")
        if self.support_level >= SupportLevel.L3:
            raise EscalationError("El incidente ya está en el nivel 3, el más alto.")
        with transaction.atomic():
            self.support_level += 1
            if not self.assignment_group or LEVEL_GROUP.match(self.assignment_group):
                self.assignment_group = level_group(self.support_level)
            self._changed_by = escalated_by
            self.save(update_fields=["support_level", "assignment_group", "updated_at"])
            return self.escalations.create(
                level=self.support_level,
                reason=reason,
                escalated_by=escalated_by,
                automatic=automatic,
            )


class Escalation(models.Model):
    """Registro de cada escalamiento: a qué nivel subió, quién y por qué.

    `called_at` queda vacío hasta que Incidentes llama a alguien de mayor cargo
    (panel «Escalamientos» del frontend).
    """

    incident = models.ForeignKey(
        Incident, on_delete=models.CASCADE, related_name="escalations", verbose_name="incidente"
    )
    level = models.PositiveSmallIntegerField(
        "nivel", choices=SupportLevel.choices, help_text="Nivel al que se escaló (2 o 3)."
    )
    reason = models.TextField("motivo")
    escalated_by = models.CharField(
        "escalado por", max_length=64, help_text="ID del usuario que escala (Accesos) o «sistema»."
    )
    automatic = models.BooleanField(
        "automático", default=False, help_text="True si lo escaló el monitor de SLA."
    )
    escalated_at = models.DateTimeField("escalado", auto_now_add=True)
    called_at = models.DateTimeField(
        "llamada realizada",
        null=True,
        blank=True,
        help_text="Cuándo se llamó al cargo mayor. Vacío = pendiente.",
    )

    class Meta:
        verbose_name = "escalamiento"
        verbose_name_plural = "escalamientos"
        ordering = ["-escalated_at", "-id"]

    def __str__(self) -> str:
        return f"{self.incident.code} → nivel {self.level}"

    def mark_called(self) -> None:
        if self.called_at is not None:
            raise EscalationError("Este escalamiento ya se marcó como llamado.")
        self.called_at = timezone.now()
        self.save(update_fields=["called_at"])


class SatisfactionSurvey(models.Model):
    """Encuesta de satisfacción (CSAT 1–5) que responde quien reportó, al resolverse."""

    incident = models.OneToOneField(
        Incident, on_delete=models.CASCADE, related_name="survey", verbose_name="incidente"
    )
    rating = models.PositiveSmallIntegerField(
        "calificación", help_text="De 1 (mal) a 5 (excelente)."
    )
    comment = models.TextField("comentario", blank=True, default="")
    submitted_by = models.CharField("respondida por", max_length=64)
    created_at = models.DateTimeField("respondida", auto_now_add=True)

    class Meta:
        verbose_name = "encuesta de satisfacción"
        verbose_name_plural = "encuestas de satisfacción"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="incident_survey_rating_between_1_and_5",
            )
        ]

    def __str__(self) -> str:
        return f"{self.rating}/5 · {self.incident.code}"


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
    "status_reason",
    "resolution_notes",
    "support_level",
    "affected_service",
    "reported_by",
    "reporter_email",
    "assigned_to",
    "assignment_group",
    "source_event_id",
    "problem_id",
    "sla_due_at",
]


# Modelos de mensajería asíncrona (Issue #506).
from incidents.messaging.models import (  # noqa: F401, E402
    OutboxMessage,
    ProcessedEvent,
    PublishedMessage,
    ReceivedEvent,
)
