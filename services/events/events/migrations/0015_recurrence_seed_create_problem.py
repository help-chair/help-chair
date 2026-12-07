"""La política global de advertencias sembrada por seed_defaults pasa de WATCH_ALERT a CREATE_PROBLEM.

La regla 7 envía a Problemas el patrón que alcanza el umbral (docs/rules.md) y 0012 ya llevó las
políticas existentes a CREATE_PROBLEM, pero seed_defaults seguía sembrando WATCH_ALERT. Solo cambia
la fila sembrada que nadie editó: la última escritura es del sistema, o no tiene editor y su
updated_at está a menos de un segundo de created_at. Lo que configuró la empresa no se toca.
"""

from datetime import timedelta

from django.db import migrations
from django.db.models import F, Q

SYSTEM_REF = "system"


def seeded_policy_creates_problem(apps, schema_editor):
    RecurrencePolicy = apps.get_model("events", "RecurrencePolicy")
    untouched = Q(updated_by_ref=SYSTEM_REF) | Q(
        updated_by_ref="", updated_at__lte=F("created_at") + timedelta(seconds=1)
    )
    RecurrencePolicy.objects.filter(
        untouched,
        created_by_ref=SYSTEM_REF,
        event_type="WARNING",
        category="",
        service__isnull=True,
        action="WATCH_ALERT",
    ).update(action="CREATE_PROBLEM")


class Migration(migrations.Migration):
    dependencies = [
        ("events", "0014_event_source_api_key_unique"),
    ]

    operations = [
        migrations.RunPython(seeded_policy_creates_problem, migrations.RunPython.noop),
    ]
