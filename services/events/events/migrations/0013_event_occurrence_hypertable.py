"""Convierte event_occurrence en hypertable de TimescaleDB con chunks de 7 días por occurred_at.

Solo corre en PostgreSQL; en SQLite (make test) no hace nada. TimescaleDB exige que la llave
primaria incluya la columna de partición, así que en la base queda (id, occurred_at) aunque el
modelo de Django siga usando ``id``. La tabla se reconstruye: la original se renombra, la nueva se
crea con CREATE TABLE ... WITH (timescaledb.hypertable), se copian las filas y el contador del id,
y se recrean los índices con sus nombres originales. La compresión queda apagada. La retención
inicial sale de EVENT_OCCURRENCE_RETENTION_DAYS (0 = sin retención) y se cambia después con
``manage.py set_occurrence_retention``.

La llave foránea hacia ``event`` no se recrea en la base: TimescaleDB la copia a cada chunk nuevo
y eso bloquea la tabla ``event`` mientras otros registros la escriben (deadlock con registros
simultáneos). El modelo no cambia; Django sigue aplicando ``on_delete=PROTECT``.

El rollback hace la reconstrucción inversa: tabla normal con llave primaria ``id`` y la llave
foránea original; al borrar la hypertable también desaparece su política de retención.
"""

from django.conf import settings
from django.db import migrations

TABLE = "event_occurrence"
OLD = "event_occurrence_old"
FOREIGN_KEY = (
    "event_occurrence_event_id_fafa63f9_fk_event_id",
    "FOREIGN KEY (event_id) REFERENCES event(id) DEFERRABLE INITIALLY DEFERRED",
)
HYPERTABLE_OPTIONS = """
    WITH (
        timescaledb.hypertable,
        timescaledb.partition_column = 'occurred_at',
        timescaledb.chunk_interval = '7 days',
        timescaledb.enable_columnstore = false,
        timescaledb.create_default_indexes = false
    )
"""


def _rebuild(schema_editor, *, primary_key, options="", foreign_keys=()):
    """Reconstruye event_occurrence con otra llave primaria, sin perder filas, id ni índices.

    Conserva los CHECK; las llaves foráneas de la tabla nueva son solo ``foreign_keys``.
    """
    quote = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT pg_get_indexdef(i.indexrelid)
            FROM pg_index i
            WHERE i.indrelid = %s::regclass
              AND NOT EXISTS (
                  SELECT 1 FROM pg_constraint c
                  WHERE c.conrelid = i.indrelid AND c.conindid = i.indexrelid
              )
            """,
            [TABLE],
        )
        indexes = [row[0] for row in cursor.fetchall()]
        cursor.execute(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = %s::regclass AND contype = 'c'",
            [TABLE],
        )
        constraints = [*cursor.fetchall(), *foreign_keys]
        cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [TABLE])
        (sequence,) = cursor.fetchone()

        cursor.execute(f"ALTER TABLE {TABLE} RENAME TO {OLD}")
        cursor.execute(f"ALTER TABLE {OLD} RENAME CONSTRAINT {TABLE}_pkey TO {OLD}_pkey")
        cursor.execute(f"ALTER SEQUENCE {sequence} RENAME TO {OLD}_id_seq")
        cursor.execute(
            f"CREATE TABLE {TABLE} (LIKE {OLD} INCLUDING DEFAULTS INCLUDING IDENTITY, "
            f"PRIMARY KEY ({primary_key})) {options}"
        )
        cursor.execute(f"INSERT INTO {TABLE} SELECT * FROM {OLD}")
        cursor.execute(
            f"SELECT setval(pg_get_serial_sequence(%s, 'id'), last_value, is_called) "
            f"FROM {OLD}_id_seq",
            [TABLE],
        )
        cursor.execute(f"DROP TABLE {OLD}")
        for definition in indexes:
            cursor.execute(definition)
        for name, definition in constraints:
            cursor.execute(f"ALTER TABLE {TABLE} ADD CONSTRAINT {quote(name)} {definition}")


def to_hypertable(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    _rebuild(schema_editor, primary_key="id, occurred_at", options=HYPERTABLE_OPTIONS)
    retention_days = settings.EVENT_OCCURRENCE_RETENTION_DAYS
    if retention_days:
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(
                "SELECT add_retention_policy(%s::regclass, drop_after => make_interval(days => %s))",
                [TABLE, retention_days],
            )


def to_plain_table(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    _rebuild(schema_editor, primary_key="id", foreign_keys=[FOREIGN_KEY])


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0012_recurrence_action_preserve_behavior"),
    ]

    operations = [
        migrations.RunPython(to_hypertable, to_plain_table),
    ]
