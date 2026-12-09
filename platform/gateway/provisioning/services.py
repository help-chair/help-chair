from dataclasses import dataclass

from django.db import IntegrityError, transaction

from .models import CompanyRegistration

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


def _sync_company_registration_from_record(record) -> None:
    registration = CompanyRegistration.objects.filter(pk=record.request_id).first()
    if registration is None:
        registration = (
            CompanyRegistration.objects.filter(subdomain=record.tenant_id)
            .order_by("-created_at")
            .first()
        )
    if registration is None:
        return

    is_local = record.host.startswith(("localhost", "127.0.0.1"))
    scheme = "http" if is_local else "https"
    derived_url = f"{scheme}://{record.host}" if record.host else ""

    if record.last_infra_status == "error" or record.directory_status == "error":
        registration.status = CompanyRegistration.STATUS_ERROR
        stage = record.last_error_stage or record.last_stage
        registration.status_message = (
            f"Error durante el aprovisionamiento ({stage})."
            if stage
            else "Error durante el aprovisionamiento."
        )
    elif record.last_infra_status == "ready" or record.directory_status == "activa":
        if registration.status != CompanyRegistration.STATUS_ACTIVE:
            registration.status = CompanyRegistration.STATUS_PROVISIONING
            registration.status_message = "Infraestructura lista; finalizando activación."
        if derived_url and not registration.service_url:
            registration.service_url = derived_url
    else:
        verified_pending = (
            registration.email_verified_at is not None
            and registration.status == CompanyRegistration.STATUS_PENDING_VERIFICATION
        )
        if verified_pending:
            registration.status = CompanyRegistration.STATUS_PROVISIONING
        if derived_url and not registration.service_url:
            registration.service_url = derived_url

    registration.save(update_fields=["status", "service_url", "status_message", "updated_at"])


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

        _sync_company_registration_from_record(record)

    return NotificationResult(
        http_status=200,
        body={"accepted": True, "event_id": event_id, "request_id": request_id},
        duplicate=False,
    )
