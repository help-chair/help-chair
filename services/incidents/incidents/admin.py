from django.contrib import admin

from .models import Escalation, Incident, IncidentHistory, SatisfactionSurvey


class EscalationInline(admin.TabularInline):
    model = Escalation
    extra = 0
    readonly_fields = ["level", "reason", "escalated_by", "automatic", "escalated_at", "called_at"]
    can_delete = False


class HistoryInline(admin.TabularInline):
    model = IncidentHistory
    extra = 0
    readonly_fields = ["changed_by", "field_name", "old_value", "new_value", "changed_at"]
    can_delete = False


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = [
        "code",
        "title",
        "priority",
        "status",
        "support_level",
        "assigned_to",
        "sla_due_at",
        "created_at",
    ]
    list_filter = ["status", "priority", "support_level", "sla_source"]
    search_fields = ["title", "reported_by", "assigned_to", "affected_service"]
    readonly_fields = [
        "code",
        "priority",
        "support_level",
        "sla_due_at",
        "sla_source",
        "sla_paused_at",
        "sla_paused_seconds",
        "sla_warning_sent_at",
        "sla_breached_at",
        "created_at",
        "updated_at",
        "resolved_at",
        "closed_at",
    ]
    fieldsets = [
        (
            None,
            {"fields": ["code", "title", "description", "status", "status_reason"]},
        ),
        ("Prioridad (impacto × urgencia)", {"fields": ["impact", "urgency", "priority"]}),
        (
            "Asignación y escalamiento",
            {
                "fields": [
                    "reported_by",
                    "reporter_email",
                    "assigned_to",
                    "assignment_group",
                    "support_level",
                ]
            },
        ),
        (
            "Relación con otros servicios",
            {"fields": ["affected_service", "source_event_id", "problem_id"]},
        ),
        ("Resolución", {"fields": ["resolution_notes"]}),
        (
            "SLA",
            {
                "fields": [
                    "sla_due_at",
                    "sla_source",
                    "sla_paused_at",
                    "sla_paused_seconds",
                    "sla_warning_sent_at",
                    "sla_breached_at",
                ]
            },
        ),
        ("Fechas", {"fields": ["created_at", "updated_at", "resolved_at", "closed_at"]}),
    ]
    inlines = [EscalationInline, HistoryInline]

    @admin.display(description="código", ordering="id")
    def code(self, obj: Incident) -> str:
        return obj.code


@admin.register(Escalation)
class EscalationAdmin(admin.ModelAdmin):
    list_display = ["incident", "level", "escalated_by", "automatic", "escalated_at", "called_at"]
    list_filter = ["level", "automatic"]


@admin.register(SatisfactionSurvey)
class SatisfactionSurveyAdmin(admin.ModelAdmin):
    list_display = ["incident", "rating", "submitted_by", "created_at"]
    list_filter = ["rating"]
