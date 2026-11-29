import uuid

from django.db import models
from django.utils import timezone

from .choices import EventState
from .event import Event


class EventNotification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="notifications")
    recipient_ref = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001
    state = models.CharField(max_length=12, choices=EventState.choices)
    response_due_at = models.DateTimeField()
    resolution_due_at = models.DateTimeField()
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "event_notification"
        indexes = [
            models.Index(
                fields=["recipient_ref", "-created_at"],
                name="ix_notif_recipient_created",
            ),
            models.Index(fields=["recipient_ref", "read_at"], name="ix_notif_recipient_read"),
        ]

    def __str__(self):
        return f"{self.state} notification for event {self.event_id}"
