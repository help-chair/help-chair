"""Esquema de usos existente adaptado a Article inglés, posterior al GIN integrado."""

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("articles", "0003_article_search_gin")]

    operations = [
        migrations.CreateModel(
            name="ArticleUsage",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("actor_id", models.UUIDField(editable=False)),
                ("company", models.TextField(editable=False)),
                ("interaction_id", models.UUIDField(editable=False)),
                (
                    "recorded_at",
                    models.DateTimeField(default=django.utils.timezone.now, editable=False),
                ),
                (
                    "article",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="usages",
                        to="articles.article",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("company", "actor_id", "interaction_id"),
                        name="kb_usage_interaction_unique",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("company__regex", r"[^\s]")),
                        name="kb_usage_company_not_blank",
                    ),
                ],
            },
        ),
    ]
