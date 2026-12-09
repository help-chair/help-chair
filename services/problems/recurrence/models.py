"""Proyección local y registro de episodios, sin alterar los modelos de Problemas."""

from django.db import models


class IncidentObservation(models.Model):
    company_ref = models.CharField(max_length=64)
    incident_ref = models.CharField(max_length=19)
    affected_service = models.CharField(max_length=100)
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField()
    payload_digest = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company_ref", "incident_ref"], name="recurrence_incident_unique"
            ),
        ]
        indexes = [
            models.Index(fields=["company_ref", "occurred_at"], name="recurrence_window_idx")
        ]

    def __str__(self):
        return f"Observation {self.pk}"


class ProcessedObservation(models.Model):
    company_ref = models.CharField(max_length=64)
    producer = models.CharField(max_length=32)
    message_id = models.UUIDField()
    message_digest = models.CharField(max_length=64)
    received_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company_ref", "producer", "message_id"], name="recurrence_message_unique"
            ),
        ]

    def __str__(self):
        return f"Processed observation {self.pk}"


class RegisteredPattern(models.Model):
    company_ref = models.CharField(max_length=64)
    policy = models.CharField(max_length=32)
    affected_service = models.CharField(max_length=100)
    evaluated_through = models.DateTimeField()
    observed_through = models.DateTimeField()
    closed_through = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company_ref", "policy", "affected_service"],
                name="registered_pattern_unique",
            ),
        ]

    def __str__(self):
        return f"Registered pattern {self.pk}"


class ProblemEpisode(models.Model):
    pattern = models.ForeignKey(RegisteredPattern, on_delete=models.PROTECT)
    number = models.PositiveIntegerField()
    problem = models.OneToOneField("problems.Problem", on_delete=models.PROTECT)
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True)
    opening_threshold = models.PositiveIntegerField()
    opening_window_days = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["pattern", "number"], name="pattern_episode_unique"),
            models.UniqueConstraint(
                fields=["pattern"],
                condition=models.Q(closed_at__isnull=True),
                name="pattern_active_episode_unique",
            ),
        ]

    def __str__(self):
        return f"Problem episode {self.pk}"


class EpisodeIncident(models.Model):
    episode = models.ForeignKey(ProblemEpisode, on_delete=models.PROTECT)
    observation = models.OneToOneField(IncidentObservation, on_delete=models.PROTECT)
    link = models.OneToOneField("problems.ProblemIncident", on_delete=models.PROTECT)

    def __str__(self):
        return f"Episode incident {self.pk}"
