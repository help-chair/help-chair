"""Candidatos N/T deterministas; no crea Problema ni ProblemaIncidente (#41)."""

from collections import defaultdict
from datetime import timedelta

from django.db import transaction

from recurrence.models import IncidentObservation
from recurrence.observations import company_lock
from recurrence.validation import ObservationError, aware_utc, reference

POLICY = "exact-service-v1"


def detect(*, company_ref, threshold, window_days, as_of, policy):
    reference(company_ref)
    aware_utc(as_of)
    if type(threshold) is not int or threshold < 1:
        raise ObservationError("positive-threshold-required")
    if type(window_days) is not int or window_days < 1:
        raise ObservationError("positive-window-days-required")
    if policy != POLICY:
        raise ObservationError("unsupported-pattern-policy")
    try:
        start = as_of - timedelta(days=window_days)
    except (OverflowError, ValueError):
        raise ObservationError("invalid-window") from None
    groups = defaultdict(list)
    with transaction.atomic():
        company_lock(company_ref)
        # Ventana (inicio, fin]; fecha del alta, nunca recepción/publicación.
        rows = IncidentObservation.objects.filter(
            company_ref=company_ref,
            occurred_at__gt=start,
            occurred_at__lte=as_of,
            received_at__lte=as_of,
        ).values_list("affected_service", "incident_ref", "occurred_at")
        for service, incident_ref, occurred in rows:
            groups[service].append((incident_ref, occurred))
    candidates = []
    for service in sorted(groups):
        incidents = groups[service]
        if len(incidents) >= threshold:
            candidates.append(
                {
                    "service": service,
                    "incident_refs": sorted((item[0] for item in incidents), key=int),
                    "count": len(incidents),
                    "first_occurred_at": min(item[1] for item in incidents).isoformat(),
                    "last_occurred_at": max(item[1] for item in incidents).isoformat(),
                }
            )
    return {
        "policy": policy,
        "company_ref": company_ref,
        "threshold": threshold,
        "window_days": window_days,
        "window_start_exclusive": start.isoformat(),
        "as_of_inclusive": as_of.isoformat(),
        "candidates": candidates,
    }
