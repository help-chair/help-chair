import hashlib
import json
import logging
import re
import secrets
from dataclasses import dataclass
from urllib import error as url_error
from urllib import request as url_request

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import CompanyRegistration, TenantProvisioningRecord

logger = logging.getLogger(__name__)

SUBDOMAIN_REGEX = re.compile(r"^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$")
RESERVED_SUBDOMAINS = {
    "www",
    "api",
    "admin",
    "app",
    "mail",
    "smtp",
    "imap",
    "pop",
    "ns1",
    "ns2",
    "status",
    "help",
    "support",
    "docs",
    "gateway",
    "auth",
    "login",
    "portal",
    "static",
    "assets",
    "cdn",
    "staging",
    "test",
    "testing",
    "dev",
    "prod",
}
ALLOWED_SIZES = {"1-10", "11-50", "51-200", "201-1000", "1000+"}
COUNTRY_REGEX = re.compile(r"^[A-Z]{2}$")


class PublicApiError(Exception):
    def __init__(
        self,
        *,
        http_status: int,
        code: str,
        detail: str,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.http_status = http_status
        self.code = code
        self.detail = detail
        self.fields = fields or {}

    def to_payload(self) -> dict:
        body: dict = {
            "code": self.code,
            "detail": self.detail,
        }
        if self.fields:
            body["fields"] = self.fields
        return body


@dataclass(frozen=True)
class ServiceResponse:
    http_status: int
    body: dict


def _ttl_hours() -> int:
    return int(getattr(settings, "PUBLIC_VERIFICATION_TTL_HOURS", 24))


def _base_domain() -> str:
    return getattr(settings, "PUBLIC_BASE_DOMAIN", "help-chair.com").strip().lower()


def _scheme() -> str:
    return getattr(settings, "PUBLIC_SCHEME", "https").strip().lower()


def _tenant_url(subdomain: str, host: str = "") -> str:
    if host:
        return f"{_scheme()}://{host}"
    return f"{_scheme()}://{subdomain}.{_base_domain()}"


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _generate_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, _hash_token(raw)


def normalize_subdomain(value: str) -> str:
    return value.strip().lower()


def evaluate_subdomain_availability(raw_subdomain: str) -> dict:
    subdomain = normalize_subdomain(raw_subdomain or "")
    if not SUBDOMAIN_REGEX.fullmatch(subdomain):
        return {"available": False, "reason": "invalid"}
    if subdomain in RESERVED_SUBDOMAINS:
        return {"available": False, "reason": "reserved"}

    if CompanyRegistration.objects.filter(subdomain=subdomain).exists():
        return {"available": False, "reason": "occupied"}

    return {"available": True}


def _validate_registration_payload(payload: object) -> tuple[dict, dict, bool]:
    if not isinstance(payload, dict):
        raise PublicApiError(
            http_status=422,
            code="validation_error",
            detail="El cuerpo de la solicitud debe ser un objeto JSON.",
        )

    fields: dict[str, str] = {}
    company = payload.get("company")
    admin = payload.get("admin")
    accepts_terms = payload.get("accepts_terms")

    if not isinstance(company, dict):
        company = {}
        fields["company"] = "Este campo es obligatorio."
    if not isinstance(admin, dict):
        admin = {}
        fields["admin"] = "Este campo es obligatorio."

    company_name = str(company.get("name") or "").strip()
    if not company_name:
        fields["company.name"] = "El nombre de la empresa es obligatorio."
    elif len(company_name) > 120:
        fields["company.name"] = "El nombre no puede exceder 120 caracteres."

    subdomain = normalize_subdomain(str(company.get("subdomain") or ""))
    if not subdomain:
        fields["company.subdomain"] = "El subdominio es obligatorio."
    elif not SUBDOMAIN_REGEX.fullmatch(subdomain):
        fields["company.subdomain"] = (
            "Usa entre 3 y 30 caracteres en minúsculas, números o guiones "
            "(sin empezar ni terminar con guion)."
        )
    elif subdomain in RESERVED_SUBDOMAINS:
        fields["company.subdomain"] = "Este subdominio está reservado."

    sector = str(company.get("sector") or "").strip()
    if len(sector) > 60:
        fields["company.sector"] = "El sector no puede exceder 60 caracteres."

    size_raw = company.get("size")
    size = ""
    if size_raw is not None and str(size_raw).strip() != "":
        size = str(size_raw).strip()
        if size not in ALLOWED_SIZES:
            fields["company.size"] = "Tamaño de empresa no válido."

    country_raw = company.get("country")
    country = ""
    if country_raw is not None and str(country_raw).strip() != "":
        country = str(country_raw).strip().upper()
        if not COUNTRY_REGEX.fullmatch(country):
            fields["company.country"] = "Usa un código de país ISO de 2 letras (ej. MX)."

    admin_name = str(admin.get("name") or "").strip()
    if not admin_name:
        fields["admin.name"] = "El nombre del administrador es obligatorio."
    elif len(admin_name) > 120:
        fields["admin.name"] = "El nombre no puede exceder 120 caracteres."

    admin_email = str(admin.get("email") or "").strip().lower()
    if not admin_email or "@" not in admin_email or "." not in admin_email.split("@")[-1]:
        fields["admin.email"] = "Ingresa un correo electrónico válido."

    if accepts_terms is not True:
        fields["accepts_terms"] = "Debes aceptar los términos y condiciones."

    if fields:
        raise PublicApiError(
            http_status=422,
            code="validation_error",
            detail="Revisa los campos marcados.",
            fields=fields,
        )

    email_domain = admin_email.split("@", 1)[1]
    return (
        {
            "name": company_name,
            "subdomain": subdomain,
            "sector": sector,
            "size": size,
            "country": country,
        },
        {
            "name": admin_name,
            "email": admin_email,
            "email_domain": email_domain,
        },
        True,
    )


def _send_verification_email(
    registration: CompanyRegistration,
    raw_verification_token: str,
) -> None:
    if not getattr(settings, "PUBLIC_SEND_VERIFICATION_EMAIL", False):
        return

    template = getattr(settings, "PUBLIC_VERIFICATION_URL_TEMPLATE", "").strip()
    if not template:
        template = f"{_scheme()}://{_base_domain()}/verificar?token={{token}}"

    verify_url = template.format(token=raw_verification_token)
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", f"noreply@{_base_domain()}")
    ttl_hours = _ttl_hours()

    try:
        send_mail(
            subject=f"Verifica tu correo para {registration.company_name}",
            message=(
                f"Hola {registration.admin_name},\n\n"
                f"Confirma tu correo para iniciar el aprovisionamiento de "
                f"{registration.subdomain}.{_base_domain()}:\n{verify_url}\n\n"
                f"Este enlace vence en {ttl_hours} horas."
            ),
            from_email=from_email,
            recipient_list=[registration.admin_email],
            fail_silently=False,
        )
    except Exception:
        logger.exception(
            "Error enviando correo de verificación para registration_id=%s",
            registration.id,
        )


def _dispatch_provisioning(registration: CompanyRegistration) -> None:
    """Dispara el aprovisionamiento si hay un endpoint configurado."""
    trigger_url = getattr(settings, "PROVISIONER_TRIGGER_URL", "").strip()
    if not trigger_url:
        logger.info(
            "Sin PROVISIONER_TRIGGER_URL; request_id=%s subdomain=%s listo para aprovisionar",
            registration.id,
            registration.subdomain,
        )
        return

    payload = {
        "request_id": str(registration.id),
        "subdomain": registration.subdomain,
        "company_name": registration.company_name,
        "admin_name": registration.admin_name,
        "admin_email": registration.admin_email,
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    trigger_token = getattr(settings, "PROVISIONER_TRIGGER_TOKEN", "").strip()
    if trigger_token:
        headers["Authorization"] = f"Bearer {trigger_token}"

    timeout_seconds = float(getattr(settings, "PROVISIONER_TRIGGER_TIMEOUT", 5.0))
    req = url_request.Request(
        trigger_url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with url_request.urlopen(req, timeout=timeout_seconds) as resp:
            logger.info(
                "Disparo enviado request_id=%s subdomain=%s status=%s",
                registration.id,
                registration.subdomain,
                getattr(resp, "status", "ok"),
            )
    except (url_error.URLError, TimeoutError, ValueError):
        logger.exception(
            "Fallo al disparar aprovisionamiento para request_id=%s subdomain=%s",
            registration.id,
            registration.subdomain,
        )


def create_company_registration(payload: object) -> ServiceResponse:
    clean_company, clean_admin, accepts_terms = _validate_registration_payload(payload)
    subdomain = clean_company["subdomain"]

    if CompanyRegistration.objects.filter(subdomain=subdomain).exists():
        raise PublicApiError(
            http_status=409,
            code="subdomain_taken",
            detail="El subdominio ya está ocupado.",
            fields={"company.subdomain": "Este subdominio ya está en uso."},
        )

    raw_tracking, hashed_tracking = _generate_token()
    raw_verification, hashed_verification = _generate_token()
    expires_at = timezone.now() + timezone.timedelta(hours=_ttl_hours())

    try:
        with transaction.atomic():
            registration = CompanyRegistration.objects.create(
                company_name=clean_company["name"],
                subdomain=subdomain,
                sector=clean_company["sector"],
                size=clean_company["size"],
                country=clean_company["country"],
                admin_name=clean_admin["name"],
                admin_email=clean_admin["email"],
                email_domain=clean_admin["email_domain"],
                accepts_terms=accepts_terms,
                status=CompanyRegistration.STATUS_PENDING_VERIFICATION,
                tracking_token=hashed_tracking,
                verification_token=hashed_verification,
                verification_expires_at=expires_at,
                status_message="Pendiente de verificación de correo.",
            )
    except IntegrityError as exc:
        raise PublicApiError(
            http_status=409,
            code="subdomain_taken",
            detail="El subdominio ya está ocupado.",
            fields={"company.subdomain": "Este subdominio ya está en uso."},
        ) from exc

    _send_verification_email(registration, raw_verification)

    return ServiceResponse(
        http_status=202,
        body={
            "id": str(registration.id),
            "subdomain": registration.subdomain,
            "status": registration.status,
            "tracking_token": raw_tracking,
        },
    )


def verify_company_email(payload: object) -> ServiceResponse:
    if not isinstance(payload, dict):
        raise PublicApiError(
            http_status=400,
            code="invalid_token",
            detail="El enlace de verificación no es válido, ya se usó o expiró.",
        )

    raw_token = str(payload.get("token") or "").strip()
    if not raw_token:
        raise PublicApiError(
            http_status=400,
            code="invalid_token",
            detail="Falta el token de verificación.",
        )

    hashed_token = _hash_token(raw_token)
    should_dispatch = False

    with transaction.atomic():
        registration = (
            CompanyRegistration.objects.select_for_update()
            .filter(verification_token=hashed_token)
            .first()
        )
        if registration is None:
            raise PublicApiError(
                http_status=400,
                code="invalid_token",
                detail="El enlace de verificación no es válido, ya se usó o expiró.",
            )

        if registration.email_verified_at is not None:
            raise PublicApiError(
                http_status=400,
                code="token_already_used",
                detail="Este enlace de verificación ya fue utilizado.",
            )

        if registration.is_verification_expired:
            raise PublicApiError(
                http_status=400,
                code="token_expired",
                detail="El enlace de verificación ha expirado.",
            )

        registration.email_verified_at = timezone.now()
        _, registration.verification_token = _generate_token()
        if registration.status == CompanyRegistration.STATUS_PENDING_VERIFICATION:
            registration.status = CompanyRegistration.STATUS_PROVISIONING
            registration.status_message = "Correo verificado. Creando tu help desk..."
            should_dispatch = True
        registration.save()

    if should_dispatch:
        _dispatch_provisioning(registration)

    return ServiceResponse(
        http_status=200,
        body={
            "id": str(registration.id),
            "subdomain": registration.subdomain,
            "status": registration.status,
            "message": registration.status_message or "Correo verificado.",
        },
    )


STAGE_TO_PROVISIONING_STEP: dict[str, str] = {
    "ownership": "databases",
    "preparing": "databases",
    "secrets": "databases",
    "databases": "databases",
    "db": "databases",
    "install": "services",
    "upgrade": "services",
    "verify": "services",
    "services": "services",
    "ready": "admin_user",
    "admin": "admin_user",
    "admin_user": "admin_user",
    "bootstrap_admin": "admin_user",
}


def _resolve_provisioning_step(
    registration: CompanyRegistration,
    record: TenantProvisioningRecord | None,
) -> str | None:
    if registration.status not in {
        CompanyRegistration.STATUS_PROVISIONING,
        CompanyRegistration.STATUS_ERROR,
    }:
        return None
    if record is None:
        return None
    raw_stage = (
        (record.last_error_stage or record.last_stage)
        if registration.status == CompanyRegistration.STATUS_ERROR
        else record.last_stage
    )
    stage_key = (raw_stage or "").strip().lower()
    if not stage_key or stage_key == "failed":
        fallback = (record.last_error_stage or "").strip().lower()
        return STAGE_TO_PROVISIONING_STEP.get(fallback)
    return STAGE_TO_PROVISIONING_STEP.get(stage_key)


def _find_provisioning_record(
    registration: CompanyRegistration,
) -> TenantProvisioningRecord | None:
    return (
        TenantProvisioningRecord.objects.filter(request_id=registration.id).first()
        or TenantProvisioningRecord.objects.filter(tenant_id=registration.subdomain)
        .order_by("-updated_at")
        .first()
    )


def _sync_registration_with_provisioning_record(
    registration: CompanyRegistration,
) -> tuple[CompanyRegistration, TenantProvisioningRecord | None]:
    record = _find_provisioning_record(registration)
    if record is None:
        return registration, None

    updated = False
    resolved_url = _tenant_url(registration.subdomain, record.host)

    if record.last_infra_status == "error" or record.directory_status == "error":
        if registration.status != CompanyRegistration.STATUS_ERROR:
            registration.status = CompanyRegistration.STATUS_ERROR
            stage = record.last_error_stage or record.last_stage
            registration.status_message = (
                f"Ocurrió un error al aprovisionar el entorno ({stage})."
                if stage
                else "Ocurrió un error al aprovisionar el entorno."
            )
            updated = True
    elif record.last_infra_status == "ready" or record.directory_status == "activa":
        if getattr(settings, "PUBLIC_ACTIVATE_ON_INFRA_READY", False):
            if registration.status != CompanyRegistration.STATUS_ACTIVE:
                registration.status = CompanyRegistration.STATUS_ACTIVE
                registration.service_url = resolved_url
                registration.status_message = "Tu help desk está listo."
                updated = True
        elif not registration.service_url and resolved_url:
            registration.service_url = resolved_url
            updated = True
    elif (
        registration.email_verified_at is not None
        and registration.status == CompanyRegistration.STATUS_PENDING_VERIFICATION
    ):
        registration.status = CompanyRegistration.STATUS_PROVISIONING
        updated = True

    if updated:
        registration.save(update_fields=["status", "service_url", "status_message", "updated_at"])

    return registration, record


def get_company_status(registration_id: str, tracking_token: str | None) -> ServiceResponse:
    if not tracking_token or not tracking_token.strip():
        raise PublicApiError(
            http_status=401,
            code="missing_tracking_token",
            detail="Falta el token de seguimiento.",
        )

    registration = CompanyRegistration.objects.filter(pk=registration_id).first()
    if registration is None:
        raise PublicApiError(
            http_status=404,
            code="not_found",
            detail="No encontramos este registro.",
        )

    provided_hash = _hash_token(tracking_token.strip())
    if not registration.tracking_token or provided_hash != registration.tracking_token:
        raise PublicApiError(
            http_status=403,
            code="forbidden",
            detail="Token de seguimiento inválido para este registro.",
        )

    registration, record = _sync_registration_with_provisioning_record(registration)

    url: str | None = None
    if registration.status == CompanyRegistration.STATUS_ACTIVE:
        url = registration.service_url or _tenant_url(registration.subdomain)

    provisioning_step = _resolve_provisioning_step(registration, record)

    body: dict = {
        "id": str(registration.id),
        "subdomain": registration.subdomain,
        "status": registration.status,
        "url": url,
        "message": registration.status_message or None,
        "provisioning_step": provisioning_step,
    }

    if (
        getattr(settings, "PUBLIC_SHOW_ACTIVATION_LINK", False)
        and registration.status == CompanyRegistration.STATUS_ACTIVE
    ):
        base_url = url or _tenant_url(registration.subdomain)
        body["activation_link"] = f"{base_url}/activar"

    return ServiceResponse(http_status=200, body=body)


def lookup_company(payload: object) -> ServiceResponse:
    if not isinstance(payload, dict):
        raise PublicApiError(
            http_status=422,
            code="validation_error",
            detail="El cuerpo de la solicitud debe ser un objeto JSON.",
        )

    query = (
        str(payload.get("query") or payload.get("subdomain") or payload.get("email") or "")
        .strip()
        .lower()
    )
    if not query:
        raise PublicApiError(
            http_status=422,
            code="validation_error",
            detail="Indica un subdominio o correo corporativo para buscar.",
            fields={"query": "Este campo es obligatorio."},
        )

    registration: CompanyRegistration | None = None

    if "@" in query:
        domain = query.split("@", 1)[1].strip()
        registration = (
            CompanyRegistration.objects.filter(admin_email=query).order_by("-created_at").first()
        )
        if registration is None and domain:
            registration = (
                CompanyRegistration.objects.filter(email_domain=domain)
                .order_by("-created_at")
                .first()
            )
    else:
        sub = normalize_subdomain(query)
        registration = CompanyRegistration.objects.filter(subdomain=sub).first()

    if registration is None:
        raise PublicApiError(
            http_status=404,
            code="not_found",
            detail="No encontramos una empresa asociada a esa consulta.",
        )

    if registration.status == CompanyRegistration.STATUS_SUSPENDED:
        raise PublicApiError(
            http_status=403,
            code="company_suspended",
            detail="Esta empresa se encuentra suspendida.",
        )

    url = registration.service_url or _tenant_url(registration.subdomain)
    return ServiceResponse(
        http_status=200,
        body={
            "subdomain": registration.subdomain,
            "url": url,
        },
    )
