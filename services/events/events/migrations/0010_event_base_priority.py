from django.db import migrations, models


def backfill_base_priority(apps, schema_editor):
    Event = apps.get_model("events", "Event")
    EventHistory = apps.get_model("events", "EventHistory")
    database = schema_editor.connection.alias
    valid_priorities = {"P1", "P2", "P3", "P4"}
    base_priorities = {}

    history = (
        EventHistory.objects.using(database)
        .filter(change_type="SYSTEM", description="Evento registrado")
        .order_by("event_id", "changed_at", "pk")
        .values_list("event_id", "metadata")
    )
    for event_id, metadata in history.iterator():
        if event_id in base_priorities or not isinstance(metadata, dict):
            continue
        priority_data = metadata.get("priority")
        if not isinstance(priority_data, dict):
            continue
        base = priority_data.get("base")
        if base in valid_priorities:
            base_priorities[event_id] = base

    events = Event.objects.using(database).filter(pk__in=base_priorities)
    batch = []
    for event in events.iterator(chunk_size=500):
        event.base_priority = base_priorities[event.pk]
        batch.append(event)
        if len(batch) == 500:
            Event.objects.using(database).bulk_update(batch, ["base_priority"])
            batch.clear()
    if batch:
        Event.objects.using(database).bulk_update(batch, ["base_priority"])


class Migration(migrations.Migration):
    dependencies = [("events", "0009_kb_auto_response")]

    operations = [
        migrations.AddField(
            model_name="event",
            name="base_priority",
            field=models.CharField(
                blank=True,
                choices=[("P1", "Crítica"), ("P2", "Alta"), ("P3", "Media"), ("P4", "Baja")],
                default=None,
                max_length=10,
                null=True,
            ),
        ),
        migrations.RunPython(backfill_base_priority, migrations.RunPython.noop),
    ]
