"""event_occurrence como hypertable de TimescaleDB (migración 0013).

Comprueba la llave primaria (id, occurred_at) sin llave foránea, los chunks de 7 días sin
compresión, la política de retención y que el conteo por ventana de similar_event_count solo
recorra los chunks recientes.
Necesita PostgreSQL con TimescaleDB; en SQLite se omite.
Se ejecuta con:  DATABASE_URL=postgres://... uv run pytest tests/test_occurrence_hypertable.py
"""

from datetime import timedelta
from io import StringIO

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from events.models import EventOccurrence
from events.services.deduplication import similar_event_count
from tests.factories import make_event

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(
        connection.vendor != "postgresql",
        reason="la hypertable requiere PostgreSQL con TimescaleDB",
    ),
]


def fetch(sql, params=None):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def retention_policies():
    return [
        drop_after
        for (drop_after,) in fetch(
            "SELECT config->>'drop_after' FROM timescaledb_information.jobs "
            "WHERE hypertable_name = 'event_occurrence' AND proc_name = 'policy_retention'"
        )
    ]


def test_event_occurrence_is_a_hypertable_with_weekly_chunks():
    assert fetch(
        "SELECT compression_enabled FROM timescaledb_information.hypertables "
        "WHERE hypertable_name = 'event_occurrence'"
    ) == [(False,)]
    assert fetch(
        "SELECT column_name, time_interval FROM timescaledb_information.dimensions "
        "WHERE hypertable_name = 'event_occurrence'"
    ) == [("occurred_at", timedelta(days=7))]
    assert not fetch(
        "SELECT 1 FROM timescaledb_information.jobs "
        "WHERE hypertable_name = 'event_occurrence' AND proc_name = 'policy_compression'"
    )


def test_primary_key_includes_the_partition_column_and_there_is_no_foreign_key():
    assert fetch(
        "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'event_occurrence'::regclass"
    ) == [("event_occurrence_pkey", "PRIMARY KEY (id, occurred_at)")]
    indexes = {
        name
        for (name,) in fetch(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'event_occurrence'"
        )
    }
    assert {"event_occurrence_pkey", "ix_occ_fp_time", "ix_occ_event_time"} <= indexes
    assert len(indexes) == 4
    assert fetch("SELECT pg_get_serial_sequence('event_occurrence', 'id')") == [
        ("public.event_occurrence_id_seq",)
    ]


def test_migration_creates_the_retention_policy_from_the_setting():
    days = settings.EVENT_OCCURRENCE_RETENTION_DAYS
    assert retention_policies() == ([f"{days} days"] if days else [])


def test_command_replaces_or_removes_the_retention_policy():
    with override_settings(EVENT_OCCURRENCE_RETENTION_DAYS=30):
        call_command("set_occurrence_retention", stdout=StringIO())
    assert retention_policies() == ["30 days"]

    with override_settings(EVENT_OCCURRENCE_RETENTION_DAYS=0):
        out = StringIO()
        call_command("set_occurrence_retention", stdout=out)
    assert retention_policies() == []
    assert "desactivada" in out.getvalue()


def test_similar_event_count_only_scans_recent_chunks():
    now = timezone.now()
    event = make_event()
    occurrences = {
        days: EventOccurrence.objects.create(
            event=event,
            occurred_at=now - timedelta(days=days),
            fingerprint=event.fingerprint,
            source="test",
        )
        for days in (1, 20, 40, 60)
    }

    with CaptureQueriesContext(connection) as queries:
        assert similar_event_count(event, window_days=7, now=now) == 1
    plan = "\n".join(row for (row,) in fetch("EXPLAIN " + queries.captured_queries[-1]["sql"]))

    chunks = {
        days: fetch(
            "SELECT tableoid::regclass::text FROM event_occurrence WHERE id = %s", [occ.pk]
        )[0][0].rsplit(".", 1)[-1]
        for days, occ in occurrences.items()
    }
    assert len(set(chunks.values())) == 4
    assert chunks[1] in plan
    for days in (20, 40, 60):
        assert chunks[days] not in plan
