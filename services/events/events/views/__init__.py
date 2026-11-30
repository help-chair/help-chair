"""Vistas de la API de Eventos (se reexportan para `events.urls`)."""

from .events import EventDetailView, EventListCreateView
from .knowledge import EventKbSurveyView
from .lifecycle import EventHistoryView, EventTransitionsView
from .notifications import EventNotificationDetailView, EventNotificationListView

__all__ = [
    "EventDetailView",
    "EventHistoryView",
    "EventKbSurveyView",
    "EventListCreateView",
    "EventNotificationDetailView",
    "EventNotificationListView",
    "EventTransitionsView",
]
