from django.urls import path  # noqa: F401

from .views import (
    BusinessServiceDetailView,
    BusinessServiceListCreateView,
    EventDetailView,
    EventHistoryView,
    EventKbSurveyView,
    EventListCreateView,
    EventNotificationDetailView,
    EventNotificationListView,
    EventSourceDetailView,
    EventSourceListCreateView,
    EventSourceRotateKeyView,
    EventTransitionsView,
    PriorityMatrixCellView,
    PriorityMatrixView,
    RecurrencePolicyDetailView,
    RecurrencePolicyListCreateView,
    SlaPolicyDetailView,
    SlaPolicyListCreateView,
)

app_name = "events"

# Endpoints de la API de eventos (montados en /api/v1/).
urlpatterns = [
    path("services", BusinessServiceListCreateView.as_view(), name="service-list"),
    path("services/<int:id>", BusinessServiceDetailView.as_view(), name="service-detail"),
    path("priority-matrix", PriorityMatrixView.as_view(), name="priority-matrix"),
    path(
        "priority-matrix/<str:impact>/<str:urgency>",
        PriorityMatrixCellView.as_view(),
        name="priority-matrix-cell",
    ),
    path("events", EventListCreateView.as_view(), name="event-list"),
    path("events/notifications", EventNotificationListView.as_view(), name="event-notifications"),
    path(
        "events/notifications/<uuid:id>",
        EventNotificationDetailView.as_view(),
        name="event-notification-detail",
    ),
    path("events/<uuid:id>", EventDetailView.as_view(), name="event-detail"),
    path("events/<uuid:id>/transitions", EventTransitionsView.as_view(), name="event-transitions"),
    path("events/<uuid:id>/history", EventHistoryView.as_view(), name="event-history"),
    path("events/<uuid:id>/kb-survey", EventKbSurveyView.as_view(), name="event-kb-survey"),
    path("sla-policies", SlaPolicyListCreateView.as_view(), name="sla-policy-list"),
    path("sla-policies/<int:id>", SlaPolicyDetailView.as_view(), name="sla-policy-detail"),
    path(
        "recurrence-policies",
        RecurrencePolicyListCreateView.as_view(),
        name="recurrence-policy-list",
    ),
    path(
        "recurrence-policies/<int:id>",
        RecurrencePolicyDetailView.as_view(),
        name="recurrence-policy-detail",
    ),
    path("sources", EventSourceListCreateView.as_view(), name="source-list"),
    path("sources/<int:id>", EventSourceDetailView.as_view(), name="source-detail"),
    path(
        "sources/<int:id>/rotate-key",
        EventSourceRotateKeyView.as_view(),
        name="source-rotate-key",
    ),
]
