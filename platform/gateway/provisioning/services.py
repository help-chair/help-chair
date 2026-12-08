from dataclasses import dataclass

from django.db import IntegrityError, transaction

ALLOWED_STATUSES = {"provisioning", "ready", "error"}
REQUIRED_FIELDS = (
    "schema_version",
    "event_id",
    "request_id",
    "sequence",
    "tenant_id",
    "environment",
    "namespace",
    "host",
    "image_tag",
    "status",
    "stage",
    "duration_seconds",
)


class NotificationValidationError(ValueError):
    pass


class OutOfOrderSequenceError(ValueError):
    pass


@dataclass(frozen=True)
class NotificationResult:
    http_status: int
    body: dict
    duplicate: bool = False


def validate_notification_payload(data: dict) -> dict:
    if not isinstance(data, dict):
        raise NotificationValidationError("El cuerpo debe ser un objeto JSON.")

    missing = [field for field in REQUIRED_FIELDS if field not in data]
    if missing:
        raise NotificationValidationError(f"Faltan campos obligatorios: {', '.join(missing)}")

    if data["schema_version"] != 1:
        raise NotificationValidationError("schema_version no soportado.")

    status = data["status"]
    if status not in ALLOWED_STATUSES:
        raise NotificationValidationError("status inválido.")

    sequence = data["sequence"]
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
        raise NotificationValidationError("sequence debe ser un entero positivo.")

    str_fields = (
        "event_id",
        "request_id",
        "tenant_id",
        "environment",
        "namespace",
        "host",
        "image_tag",
        "stage",
    )
    for str_field in str_fields:
        val = data[str_field]
        if not isinstance(val, str) or not val.strip():
            raise NotificationValidationError(f"Campo {str_field} inválido.")

    duration = data["duration_seconds"]
    if not isinstance(duration, int | float) or isinstance(duration, bool) or duration < 0:
        raise NotificationValidationError("duration_seconds inválido.")

    return data


def _map_directory_status(infra_status: str, current_status: str) -> str:
    # 'ready' indica infraestructura lista; la transición final a 'activa' ocurre
    # con el flujo de activación del administrador (#350), salvo que ya esté 'activa'.
    if infra_status == "error":
        return "error"
    if infra_status == "ready":
        return "activa" if current_status == "activa" else "aprovisionando"
    return "aprovisionando"


def process_provisioning_notification(
    payload: dict,
    *,
    notification_model,
    record_model,
    idempotency_header: str | None = None,
) -> NotificationResult:
    data = validate_notification_payload(payload)
    event_id = str(data["event_id"]).strip()
    request_id = str(data["request_id"]).strip()
    sequence = int(data["sequence"])

    if idempotency_header and idempotency_header.strip() != event_id:
        raise NotificationValidationError("Idempotency-Key no coincide con event_id.")

    with transaction.atomic():
        existing_event = (
            notification_model.objects.select_for_update().filter(event_id=event_id).first()
        )
        if existing_event is not None:
            if str(existing_event.request_id) != request_id:
                raise NotificationValidationError("event_id ya existe con otro request_id.")
            return NotificationResult(
                http_status=200,
                body={"accepted": True, "event_id": event_id, "request_id": request_id},
                duplicate=True,
            )

        record, _ = record_model.objects.select_for_update().get_or_create(
            request_id=request_id,
            defaults={
                "tenant_id": data["tenant_id"].strip(),
                "environment": data["environment"].strip(),
                "namespace": data["namespace"].strip(),
                "host": data["host"].strip(),
                "image_tag": data["image_tag"].strip(),
                "last_sequence": 0,
                "directory_status": "aprovisionando",
                "last_infra_status": "provisioning",
                "last_stage": "",
                "last_error_stage": "",
                "last_duration_seconds": 0.0,
            },
        )

        if sequence <= record.last_sequence:
            raise OutOfOrderSequenceError(
                f"Secuencia {sequence} fuera de orden para {request_id} "
                f"(actual={record.last_sequence})."
            )

        try:
            notification_model.objects.create(
                event_id=event_id,
                request_id=request_id,
                sequence=sequence,
                schema_version=int(data["schema_version"]),
                tenant_id=data["tenant_id"].strip(),
                environment=data["environment"].strip(),
                namespace=data["namespace"].strip(),
                host=data["host"].strip(),
                image_tag=data["image_tag"].strip(),
                status=data["status"],
                stage=data["stage"].strip(),
                duration_seconds=float(data["duration_seconds"]),
            )
        except IntegrityError as exc:
            # Si hubo carrera por event_id duplicado, verificar si coincide request_id
            raced = notification_model.objects.filter(event_id=event_id).first()
            if raced and str(raced.request_id) == request_id:
                return NotificationResult(
                    http_status=200,
                    body={"accepted": True, "event_id": event_id, "request_id": request_id},
                    duplicate=True,
                )
            raise OutOfOrderSequenceError("Conflicto de secuencia o evento duplicado.") from exc

        infra_status = data["status"]
        record.last_sequence = sequence
        record.last_infra_status = infra_status
        record.last_stage = data["stage"].strip()
        record.last_duration_seconds = float(data["duration_seconds"])
        record.image_tag = data["image_tag"].strip()
        record.namespace = data["namespace"].strip()
        record.host = data["host"].strip()
        record.directory_status = _map_directory_status(infra_status, record.directory_status)
        if infra_status == "error":
            record.last_error_stage = data["stage"].strip()
        record.save()

    return NotificationResult(
        http_status=200,
        body={"accepted": True, "event_id": event_id, "request_id": request_id},
        duplicate=False,
    )
