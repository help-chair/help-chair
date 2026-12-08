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
