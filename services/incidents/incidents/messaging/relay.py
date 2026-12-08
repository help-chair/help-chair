import json
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import DatabaseError, transaction
from django.db.models import Q
from django.utils import timezone

from .messages import envelope
from .models import OutboxMessage, OutboxStatus, PublishedMessage

logger = logging.getLogger(__name__)


class TransientPublishError(Exception):
    pass


def encode(message):
    return json.dumps(message, ensure_ascii=False).encode("utf-8")


OUTBOX_LEASE_SECONDS = getattr(
    settings,
    "INCIDENT_OUTBOX_LEASE_SECONDS",
    60,
)


def claim_pending(batch_size, now):
    lease_owner = uuid.uuid4()
    lease_until = now + timedelta(seconds=OUTBOX_LEASE_SECONDS)

    with transaction.atomic():
        queryset = (
            OutboxMessage.objects.select_for_update(skip_locked=True)
            if connection_features_skip_locked()
            else OutboxMessage.objects.select_for_update()
        )
        queryset = (
            queryset.filter(
                status=OutboxStatus.PENDING,
                next_attempt_at__lte=now,
            )
            .filter(
                Q(lease_owner__isnull=True)
                | Q(leased_until__isnull=True)
                | Q(leased_until__lte=now)
            )
            .order_by("created_at", "id")
        )

        claimed = list(queryset[:batch_size])
        for message in claimed:
            message.lease_owner = lease_owner
            message.leased_until = lease_until
        OutboxMessage.objects.bulk_update(
            claimed,
            ["lease_owner", "leased_until"],
        )
        return [(message, lease_owner) for message in claimed]


def connection_features_skip_locked():
    from django.db import connection

    return connection.features.has_select_for_update_skip_locked


def record_publish_failure(message_id, lease_owner, error, max_attempts, now):
    with transaction.atomic():
        message = (
            OutboxMessage.objects.select_for_update()
            .filter(id=message_id, lease_owner=lease_owner)
            .first()
        )
        if message is None:
            return {"retried": 0, "failed": 0}

        message.publish_attempts += 1
        message.last_error = f"{type(error).__name__}: {error}"[:2000]
        if message.publish_attempts >= max_attempts:
            message.status = OutboxStatus.FAILED
            message.lease_owner = None
            message.leased_until = None
            message.save(
                update_fields=[
                    "publish_attempts",
                    "last_error",
                    "status",
                    "lease_owner",
                    "leased_until",
                ]
            )
            return {"retried": 0, "failed": 1}

        delay = min(
            settings.INCIDENT_OUTBOX_BACKOFF_MAX_SECONDS,
            settings.INCIDENT_OUTBOX_BACKOFF_BASE_SECONDS
            * 2 ** max(message.publish_attempts - 1, 0),
        )
        message.next_attempt_at = now + timedelta(seconds=delay)
        message.lease_owner = None
        message.leased_until = None
        message.save(
            update_fields=[
                "publish_attempts",
                "last_error",
                "next_attempt_at",
                "lease_owner",
                "leased_until",
            ]
        )
        return {"retried": 1, "failed": 0}


def mark_published(message_id, lease_owner, now):
    try:
        with transaction.atomic():
            message = (
                OutboxMessage.objects.select_for_update()
                .filter(
                    id=message_id,
                    lease_owner=lease_owner,
                    status=OutboxStatus.PENDING,
                )
                .first()
            )
            if message is None:
                return False
            message.status = OutboxStatus.PUBLISHED
            message.published_at = now
            message.publish_attempts += 1
            message.last_error = ""
            message.lease_owner = None
            message.leased_until = None
            message.save(
                update_fields=[
                    "status",
                    "published_at",
                    "publish_attempts",
                    "last_error",
                    "lease_owner",
                    "leased_until",
                ]
            )
            PublishedMessage.objects.get_or_create(outbox_message=message)
            return True
    except DatabaseError:
        logger.exception("incident_outbox_status_update_failed")
        return False


def publish_pending(publisher, batch_size=None, max_attempts=None, now=None):
    batch_size = batch_size or settings.INCIDENT_OUTBOX_BATCH_SIZE
    max_attempts = max_attempts or settings.INCIDENT_OUTBOX_MAX_ATTEMPTS
    now = now or timezone.now()
    published = 0
    retried = 0
    failed = 0

    for message, lease_owner in claim_pending(batch_size, now):
        try:
            body = encode(envelope(message))
            publisher.publish(
                message.subject,
                body,
                message_id=str(message.id),
            )
        except TransientPublishError as error:
            failure = record_publish_failure(
                message.id,
                lease_owner,
                error,
                max_attempts,
                now,
            )
            retried += failure["retried"]
            failed += failure["failed"]
            logger.warning("incident_outbox_broker_unavailable")
            break
        except Exception as error:
            failure = record_publish_failure(
                message.id,
                lease_owner,
                error,
                max_attempts,
                now,
            )
            retried += failure["retried"]
            failed += failure["failed"]
            continue

        if mark_published(message.id, lease_owner, now):
            published += 1

    return {
        "published": published,
        "retried": retried,
        "failed": failed,
    }


def drain(publisher, batch_size=None, max_attempts=None):
    total = {"published": 0, "retried": 0, "failed": 0}
    while True:
        result = publish_pending(
            publisher,
            batch_size=batch_size,
            max_attempts=max_attempts,
        )
        for key in total:
            total[key] += result[key]
        if result["published"] == 0 and result["retried"] == 0 and result["failed"] == 0:
            return total
