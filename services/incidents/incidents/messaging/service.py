from django.db import IntegrityError, transaction
from django.utils import timezone

from incidents.models import Incident

from .messages import enqueue_observed
from .models import ProcessedEvent, ReceivedEvent


class ReceivedEventConflict(ValueError):
    pass


@transaction.atomic
def create_incident(validated_data, *, idempotency_key=None, processed_payload_hash=None):
    source_event_id = str(validated_data.get("source_event_id") or "").strip()
    if idempotency_key:
        received = (
            ReceivedEvent.objects.select_for_update().filter(message_id=idempotency_key).first()
        )
        if received:
            if processed_payload_hash and received.payload_hash != processed_payload_hash:
                raise ReceivedEventConflict("El mismo message.id recibió contenido diferente.")
            existing = Incident.objects.filter(pk=received.incident_id).first()
            if existing:
                return existing, True

    if source_event_id:
        processed = (
            ProcessedEvent.objects.select_for_update()
            .filter(source_event_id=source_event_id)
            .first()
        )
        if processed:
            if processed.incident_id:
                existing = Incident.objects.filter(pk=processed.incident_id).first()
                if existing:
                    if idempotency_key:
                        try:
                            ReceivedEvent.objects.get_or_create(
                                message_id=idempotency_key,
                                defaults={
                                    "source_event_id": source_event_id,
                                    "incident_id": existing.pk,
                                    "payload_hash": processed_payload_hash or "",
                                    "received_at": timezone.now(),
                                },
                            )
                        except IntegrityError:
                            pass
                    return existing, True
            existing = Incident.objects.filter(source_event_id=source_event_id).first()
            if existing:
                if idempotency_key:
                    ReceivedEvent.objects.get_or_create(
                        message_id=idempotency_key,
                        defaults={
                            "source_event_id": source_event_id,
                            "incident_id": existing.pk,
                            "payload_hash": processed_payload_hash or "",
                            "received_at": timezone.now(),
                        },
                    )
                return existing, True

    try:
        with transaction.atomic():
            incident = Incident.objects.create(**validated_data)
            if source_event_id:
                ProcessedEvent.objects.create(
                    source_event_id=source_event_id,
                    incident_id=incident.pk,
                )
            if idempotency_key:
                ReceivedEvent.objects.create(
                    message_id=idempotency_key,
                    source_event_id=source_event_id,
                    incident_id=incident.pk,
                    payload_hash=processed_payload_hash or "",
                    received_at=timezone.now(),
                )
            enqueue_observed(incident)
    except IntegrityError:
        if idempotency_key:
            received = ReceivedEvent.objects.filter(message_id=idempotency_key).first()
            if received:
                if processed_payload_hash and received.payload_hash != processed_payload_hash:
                    raise ReceivedEventConflict(
                        "El mismo message.id recibió contenido diferente."
                    ) from None
                existing = Incident.objects.filter(pk=received.incident_id).first()
                if existing:
                    return existing, True
        if source_event_id:
            existing = Incident.objects.filter(source_event_id=source_event_id).first()
            if existing:
                return existing, True
        raise
    return incident, False
