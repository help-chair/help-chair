from django.conf import settings
from rest_framework import serializers


def nullable_text(value):
    """La BD guarda "" en los textos opcionales; la API (contrato) devuelve null."""
    return None if value == "" else value


class ErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    fields = serializers.DictField(child=serializers.CharField(), required=False)


# Campos obligatorios de cada componente según contracts/events/openapi.yaml.
REQUIRED_BY_COMPONENT = {
    "EventCreate": ["origin", "title", "message"],
    "EventRead": [
        "id",
        "origin",
        "event_type",
        "category",
        "title",
        "message",
        "payload",
        "state",
        "action_required",
        "fingerprint",
        "occurrence_count",
        "first_seen_at",
        "last_seen_at",
        "created_at",
        "updated_at",
    ],
    "EventListItem": [
        "id",
        "origin",
        "event_type",
        "category",
        "title",
        "state",
        "occurrence_count",
        "last_seen_at",
        "created_at",
    ],
    "EventDetail": [
        "id",
        "origin",
        "event_type",
        "category",
        "title",
        "message",
        "payload",
        "state",
        "action_required",
        "fingerprint",
        "occurrence_count",
        "first_seen_at",
        "last_seen_at",
        "created_at",
        "updated_at",
    ],
    "RoutingEntry": [
        "destination",
        "rule_code",
        "status",
        "remote_id",
        "attempts",
        "last_error",
        "sent_at",
    ],
    "EventPage": ["count", "results"],
    "Error": ["code", "detail"],
    # Ciclo de vida
    "EventTransition": ["to_state"],
    "AllowedTransitions": ["state", "allowed"],
    "EventHistoryEntry": ["id", "changed_at", "change_type", "actor_type"],
    "EventHistoryPage": ["count", "results"],
    "EventNotification": [
        "id",
        "event_id",
        "state",
        "response_due_at",
        "resolution_due_at",
        "created_at",
        "read_at",
    ],
    "EventNotificationPage": ["count", "results"],
    "KbSurveyAnswer": ["resolved"],
    "BusinessServiceConfig": [
        "id",
        "code",
        "name",
        "description",
        "importance",
        "owner_department_ref",
        "is_active",
        "created_at",
        "updated_at",
    ],
    "BusinessServiceConfigCreate": ["code", "name", "importance"],
    "BusinessServiceConfigPage": ["count", "results"],
    "BusinessServiceConfigPatch": [],
    "BusinessServiceConfigPut": ["name", "importance", "is_active"],
    "PriorityMatrixCell": ["impact", "urgency", "priority"],
    "PriorityMatrixPage": ["items"],
    "SlaPolicy": [
        "id",
        "service_code",
        "priority",
        "response_minutes",
        "resolution_minutes",
        "uses_business_hours",
        "created_at",
        "updated_at",
    ],
    "SlaPolicyCreate": ["priority", "response_minutes", "resolution_minutes"],
    "SlaPolicyUpdate": [],
    "RecurrencePolicy": [
        "id",
        "event_type",
        "category",
        "service_code",
        "threshold_count",
        "window_days",
        "action",
        "is_active",
        "created_at",
        "updated_at",
    ],
    "RecurrencePolicyCreate": ["threshold_count", "window_days", "action"],
    "RecurrencePolicyUpdate": [],
    "EventSource": ["id", "name", "kind", "is_active", "created_at", "updated_at"],
    "EventSourceCreate": ["name", "kind"],
    "EventSourceUpdate": [],
    "EventSourceWithKey": [
        "id",
        "name",
        "kind",
        "is_active",
        "created_at",
        "updated_at",
        "api_key",
    ],
}


def contract_required_postprocessing(result, generator, request, public):
    """Hook de drf-spectacular: alinea los `required` generados con los del contrato."""
    schemas = result.get("components", {}).get("schemas", {})
    event_create_payload = schemas.get("EventCreate", {}).get("properties", {}).get("payload")
    if event_create_payload is not None:
        event_create_payload["description"] = (
            f"Objeto JSON de hasta {settings.EVENT_PAYLOAD_MAX_BYTES} bytes "
            "al serializarse como JSON UTF-8."
        )
        event_create_payload["x-maxSerializedBytes"] = settings.EVENT_PAYLOAD_MAX_BYTES

    responses = result.setdefault("components", {}).setdefault("responses", {})
    error_response_codes = {
        "400": ("BadRequest", "Solicitud inválida"),
        "405": ("MethodNotAllowed", "Método no permitido"),
        "413": ("PayloadTooLarge", "Cuerpo de solicitud demasiado grande"),
        "415": ("UnsupportedMediaType", "Tipo de contenido no soportado"),
    }
    for _code, (name, description) in error_response_codes.items():
        responses[name] = {
            "description": description,
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
        }

    for path_item in result.get("paths", {}).values():
        for method, operation in path_item.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            operation.setdefault("responses", {}).setdefault(
                "405", {"$ref": "#/components/responses/MethodNotAllowed"}
            )
            if method in {"post", "put", "patch"}:
                operation["x-maxRequestBodyBytes"] = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
                for code, (name, _) in error_response_codes.items():
                    if code == "405":
                        continue
                    operation["responses"].setdefault(
                        code, {"$ref": f"#/components/responses/{name}"}
                    )

    for name, required in REQUIRED_BY_COMPONENT.items():
        if name in schemas:
            if required:
                schemas[name]["required"] = required
            else:
                schemas[name].pop("required", None)
    matrix_items = schemas.get("PriorityMatrixPage", {}).get("properties", {}).get("items")
    if matrix_items is not None:
        matrix_items["minItems"] = 9
        matrix_items["maxItems"] = 9

    security_by_operation = {
        ("/events", "get"): [],
        ("/events", "post"): [{"bearerAuth": []}, {"apiKeyAuth": []}, {}],
        ("/events/{id}", "get"): [],
        ("/events/{id}", "patch"): [{"bearerAuth": []}],
        ("/events/{id}/history", "get"): [],
        ("/events/{id}/kb-survey", "post"): [{"bearerAuth": []}],
        ("/events/{id}/transitions", "get"): [],
        ("/events/{id}/transitions", "post"): [{"bearerAuth": []}],
        ("/events/notifications", "get"): [{"bearerAuth": []}],
        ("/events/notifications/{id}", "patch"): [{"bearerAuth": []}],
        ("/services", "get"): [{"bearerAuth": []}],
        ("/services", "post"): [{"bearerAuth": []}],
        ("/services/{id}", "get"): [{"bearerAuth": []}],
        ("/services/{id}", "put"): [{"bearerAuth": []}],
        ("/services/{id}", "patch"): [{"bearerAuth": []}],
        ("/services/{id}", "delete"): [{"bearerAuth": []}],
        ("/priority-matrix", "get"): [{"bearerAuth": []}],
        ("/priority-matrix/{impact}/{urgency}", "put"): [{"bearerAuth": []}],
        ("/sla-policies", "get"): [{"bearerAuth": []}],
        ("/sla-policies", "post"): [{"bearerAuth": []}],
        ("/sla-policies/{id}", "get"): [{"bearerAuth": []}],
        ("/sla-policies/{id}", "patch"): [{"bearerAuth": []}],
        ("/sla-policies/{id}", "delete"): [{"bearerAuth": []}],
        ("/recurrence-policies", "get"): [{"bearerAuth": []}],
        ("/recurrence-policies", "post"): [{"bearerAuth": []}],
        ("/recurrence-policies/{id}", "get"): [{"bearerAuth": []}],
        ("/recurrence-policies/{id}", "patch"): [{"bearerAuth": []}],
        ("/recurrence-policies/{id}", "delete"): [{"bearerAuth": []}],
        ("/sources", "get"): [{"bearerAuth": []}],
        ("/sources", "post"): [{"bearerAuth": []}],
        ("/sources/{id}", "get"): [{"bearerAuth": []}],
        ("/sources/{id}", "patch"): [{"bearerAuth": []}],
        ("/sources/{id}", "delete"): [{"bearerAuth": []}],
        ("/sources/{id}/rotate-key", "post"): [{"bearerAuth": []}],
    }
    for (path, method), security in security_by_operation.items():
        operation = result.get("paths", {}).get(path, {}).get(method)
        if operation is not None:
            operation["security"] = security
    return result
