import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class CatalogItem(models.Model):
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ChangeApproverConfig(models.Model):
    """Aprobador por defecto configurado durante el onboarding de la empresa."""

    default_approver_id = models.CharField(max_length=64, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Configuración de aprobador de cambios"

    def __str__(self) -> str:
        return self.default_approver_id or "Sin aprobador por defecto"

    @classmethod
    def get_default_approver_id(cls) -> str:
        config = cls.objects.filter(pk=1).first() or cls.objects.order_by("-id").first()
        return config.default_approver_id if config else ""


class ServiceRequest(models.Model):
    class Status(models.TextChoices):
        NEW = "nuevo", "Nuevo"
        ASSIGNED = "asignado", "Asignado"
        IN_PROGRESS = "en_proceso", "En proceso"
        IMPLEMENTED = "implementado", "Implementado"
        RESOLVED = "resuelto", "Resuelto"
        CLOSED = "cerrado", "Cerrado"
        REOPENED = "reabierto", "Reabierto"
        CANCELLED = "cancelado", "Cancelado"

    class RequestType(models.TextChoices):
        SERVICE = "servicio", "Servicio"
        CHANGE = "cambio", "Cambio"

    class ApprovalStatus(models.TextChoices):
        NOT_REQUIRED = "no_requerida", "No requerida"
        PENDING = "pendiente", "Pendiente de aprobación"
        APPROVED = "aprobado", "Aprobado"
        REJECTED = "rechazado", "Rechazado"

    TRANSITIONS = {
        Status.NEW: {Status.ASSIGNED, Status.CANCELLED},
        Status.ASSIGNED: {Status.IN_PROGRESS, Status.CANCELLED},
        Status.IN_PROGRESS: {Status.RESOLVED, Status.IMPLEMENTED, Status.CANCELLED},
        Status.IMPLEMENTED: {Status.CLOSED, Status.REOPENED},
        Status.RESOLVED: {Status.CLOSED, Status.REOPENED},
        Status.REOPENED: {Status.ASSIGNED, Status.IN_PROGRESS},
        Status.CLOSED: set(),
        Status.CANCELLED: set(),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_type = models.CharField(
        max_length=20, choices=RequestType.choices, default=RequestType.SERVICE
    )
    service = models.ForeignKey(CatalogItem, on_delete=models.PROTECT, related_name="requests")
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)

    approval_status = models.CharField(
        max_length=20,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.NOT_REQUIRED,
    )
    # Referencias a usuarios de Accesos: su id es un UUID, así que se guardan como texto
    # (igual que Incidencias y Eventos). Vacío = sin definir.
    approver_id = models.CharField(max_length=64, blank=True, default="")
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)

    requester_id = models.CharField(max_length=64, blank=True, default="")
    assignee_id = models.CharField(max_length=64, blank=True, default="")
    event_id = models.CharField(max_length=64, blank=True, default="", db_index=True)

    cancellation_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "assignee_id"]),
            models.Index(fields=["request_type", "approval_status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["event_id"],
                condition=~models.Q(event_id=""),
                name="unique_non_empty_event_id",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.get_status_display()})"

    @property
    def requires_approval(self) -> bool:
        return self.request_type == self.RequestType.CHANGE

    def can_transition_to(self, next_status: str) -> bool:
        if next_status not in self.TRANSITIONS[self.status]:
            return False
        if next_status == self.Status.IMPLEMENTED and not self.requires_approval:
            return False
        if (
            self.requires_approval
            and next_status
            in {
                self.Status.IN_PROGRESS,
                self.Status.RESOLVED,
                self.Status.IMPLEMENTED,
            }
            and self.approval_status != self.ApprovalStatus.APPROVED
        ):
            return False
        return True
    
    def mark_implemented(self) -> None:
        if self.request_type != self.RequestType.CHANGE:
            raise ValueError(
                "Solo las peticiones de tipo 'cambio' pueden marcarse como implementadas."
            )
        if self.approval_status != self.ApprovalStatus.APPROVED:
            raise ValueError("El cambio debe estar aprobado antes de marcarse como implementado.")
        if self.status != self.Status.IN_PROGRESS:
            raise ValueError(
                "El cambio debe estar en estado 'en_proceso' para marcarse como implementado."
            )
        self.status = self.Status.IMPLEMENTED
        self.save(update_fields=["status", "updated_at"])

class SatisfactionSurvey(models.Model):
    """Encuesta de satisfacción (CSAT) que responde el solicitante al cierre.

    Una por petición. Si la petición estaba resuelta, responderla la cierra.
    """

    service_request = models.OneToOneField(
        ServiceRequest, on_delete=models.CASCADE, related_name="survey"
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(max_length=500, blank=True)
    # Referencia (UUID) al usuario de Accesos que respondió.
    respondent_id = models.CharField(max_length=64, blank=True, default="")
    answered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="survey_rating_between_1_and_5",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.rating}/5 · {self.service_request_id}"