import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("articles", "0004_article_usage")]
    operations = [migrations.CreateModel(
        name="ArticleFeedback",
        fields=[
            ("usage", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, primary_key=True, related_name="feedback", serialize=False, to="articles.articleusage")),
            ("is_helpful", models.BooleanField()),
            ("created_at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
            ("updated_at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
        ],
        options={"constraints": [models.CheckConstraint(condition=models.Q(("updated_at__gte", models.F("created_at"))), name="kb_feedback_dates_valid")]},
    )]
