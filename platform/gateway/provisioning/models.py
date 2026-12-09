import uuid

from django.db import models
from django.utils import timezone


class ProvisioningNotification(models.Model):
    event_id = models.UUIDField(unique=True, db_index=True)
    request_id = models.UUIDField(db_index=True)
    sequence = models.PositiveIntegerField()
    schema_version = models.PositiveIntegerField(default=1)

    tenant_id = models.CharField(max_length=128, db_index=True)
    environment = models.CharField(max_length=64)
    namespace = models.CharField(max_length=128)
    host = models.CharField(max_length=255)
    image_tag = models.CharField(max_length=255)

    status = models.CharField(max_length=32)  # provisioning | ready | error
    stage = models.CharField(max_length=64)
    duration_seconds = models.FloatField(default=0.0)

    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["request_id", "sequence", "received_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["request_id", "sequence"],
                name="uniq_provisioning_request_sequence",
            )
        ]

    def __str__(self) -> str:
        return f"{self.request_id}#{self.sequence} ({self.status}/{self.stage})"


class TenantProvisioningRecord(models.Model):
    request_id = models.UUIDField(unique=True, db_index=True)
    tenant_id = models.CharField(max_length=128, db_index=True)
    environment = models.CharField(max_length=64)
    namespace = models.CharField(max_length=128)
    host = models.CharField(max_length=255)
    image_tag = models.CharField(max_length=255)

    last_sequence = models.PositiveIntegerField(default=0)
    # Estados del directorio: pendiente_verificacion | aprovisionando | activa | suspendida | error
    directory_status = models.CharField(max_length=32, default="aprovisionando")
    last_infra_status = models.CharField(max_length=32, default="provisioning")
    last_stage = models.CharField(max_length=64, default="")
    last_error_stage = models.CharField(max_length=64, blank=True, default="")
    last_duration_seconds = models.FloatField(default=0.0)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.tenant_id} [{self.directory_status}]"


class CompanyRegistration(models.Model):
    STATUS_PENDING_VERIFICATION = "pending_verification"
    STATUS_PROVISIONING = "provisioning"
    STATUS_ACTIVE = "active"
    STATUS_SUSPENDED = "suspended"
    STATUS_ERROR = "error"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_name = models.CharField(max_length=120)
    subdomain = models.SlugField(max_length=30, unique=True, db_index=True)
    sector = models.CharField(max_length=60, blank=True, default="")
    size = models.CharField(max_length=16, blank=True, default="")
    country = models.CharField(max_length=2, blank=True, default="")

    admin_name = models.CharField(max_length=120)
    admin_email = models.EmailField(db_index=True)
    email_domain = models.CharField(max_length=255, db_index=True)
    accepts_terms = models.BooleanField(default=False)

    status = models.CharField(max_length=32, default=STATUS_PENDING_VERIFICATION)
    tracking_token = models.CharField(max_length=128, unique=True)
    verification_token = models.CharField(max_length=128, unique=True)
    verification_expires_at = models.DateTimeField()
    email_verified_at = models.DateTimeField(null=True, blank=True)
    service_url = models.URLField(blank=True, default="")
    status_message = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"], name="idx_comp_reg_status_created"),
            models.Index(fields=["email_domain"], name="idx_comp_reg_email_domain"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["subdomain"],
                name="uniq_company_registration_subdomain",
            ),
            models.UniqueConstraint(
                fields=["tracking_token"],
                name="uniq_company_registration_tracking_token",
            ),
            models.UniqueConstraint(
                fields=["verification_token"],
                name="uniq_company_registration_verification_token",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.subdomain} [{self.status}]"

    @property
    def is_verification_expired(self) -> bool:
        return timezone.now() > self.verification_expires_at
