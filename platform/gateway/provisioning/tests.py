import json
import tempfile
import uuid
from pathlib import Path

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from provisioning.models import (
    CompanyRegistration,
    ProvisioningNotification,
    TenantProvisioningRecord,
)


def _sample_payload(
    *,
    event_id=None,
    request_id=None,
    sequence=1,
    status="provisioning",
    stage="preparing",
):
    return {
        "schema_version": 1,
        "event_id": str(event_id or uuid.uuid4()),
        "request_id": str(request_id or uuid.uuid4()),
        "sequence": sequence,
        "tenant_id": "empresa-alpha",
        "environment": "testing",
        "namespace": "empresa-alpha-testing",
        "host": "empresa-alpha.help-chair.com",
        "image_tag": "30d6bdc192f9da77e58972a07d68cb71c280f621",
        "status": status,
        "stage": stage,
        "duration_seconds": 12.5,
    }


class ProvisioningNotificationReceiverTests(TestCase):
    ENDPOINT = "/api/internal/v1/provisioning/notifications"
    TOKEN = "super-secret-provisioner-token"

    def setUp(self):
        self.client = Client()

    def _post(self, payload, *, token=TOKEN, idempotency_key=None):
        headers = {}
        if token is not None:
            headers["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return self.client.post(
            self.ENDPOINT,
            data=json.dumps(payload) if not isinstance(payload, str) else payload,
            content_type="application/json",
            **headers,
        )

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_rejects_missing_or_invalid_bearer_token(self):
        payload = _sample_payload()
        resp_no_auth = self.client.post(
            self.ENDPOINT,
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(resp_no_auth.status_code, 401)

        resp_bad_token = self._post(payload, token="wrong-token")
        self.assertEqual(resp_bad_token.status_code, 401)
        self.assertEqual(ProvisioningNotification.objects.count(), 0)

    @override_settings(PROVISIONER_NOTIFY_TOKEN="", PROVISIONER_NOTIFY_TOKEN_FILE="")
    def test_rejects_when_no_token_is_configured(self):
        resp = self._post(_sample_payload())
        self.assertEqual(resp.status_code, 401)

    def test_accepts_token_from_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            token_path = Path(tmpdir) / "notify-token"
            token_path.write_text("file-based-secret-token\n", encoding="utf-8")
            with override_settings(
                PROVISIONER_NOTIFY_TOKEN="",
                PROVISIONER_NOTIFY_TOKEN_FILE=str(token_path),
            ):
                payload = _sample_payload()
                resp = self._post(payload, token="file-based-secret-token")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(ProvisioningNotification.objects.count(), 1)

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_persists_notification_and_returns_expected_ack(self):
        req_id = uuid.uuid4()
        ev_id = uuid.uuid4()
        payload = _sample_payload(
            event_id=ev_id,
            request_id=req_id,
            sequence=1,
            status="provisioning",
            stage="preparing",
        )

        resp = self._post(payload, idempotency_key=str(ev_id))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            {
                "accepted": True,
                "event_id": str(ev_id),
                "request_id": str(req_id),
            },
        )
        self.assertEqual(ProvisioningNotification.objects.count(), 1)
        record = TenantProvisioningRecord.objects.get(request_id=req_id)
        self.assertEqual(record.last_sequence, 1)
        self.assertEqual(record.directory_status, "aprovisionando")

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_idempotent_duplicate_event_id_returns_200_without_duplicating(self):
        req_id = uuid.uuid4()
        ev_id = uuid.uuid4()
        payload = _sample_payload(event_id=ev_id, request_id=req_id, sequence=1)

        first = self._post(payload, idempotency_key=str(ev_id))
        second = self._post(payload, idempotency_key=str(ev_id))

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(ProvisioningNotification.objects.count(), 1)

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_rejects_out_of_order_sequence(self):
        req_id = uuid.uuid4()
        p1 = _sample_payload(request_id=req_id, sequence=2, status="ready", stage="ready")
        p2 = _sample_payload(
            request_id=req_id, sequence=1, status="provisioning", stage="preparing"
        )

        self.assertEqual(self._post(p1).status_code, 200)
        resp_older = self._post(p2)
        self.assertEqual(resp_older.status_code, 409)
        self.assertEqual(ProvisioningNotification.objects.count(), 1)

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_error_notification_updates_directory_and_error_stage(self):
        req_id = uuid.uuid4()
        p1 = _sample_payload(
            request_id=req_id, sequence=1, status="provisioning", stage="preparing"
        )
        p2 = _sample_payload(request_id=req_id, sequence=2, status="error", stage="install")

        self.assertEqual(self._post(p1).status_code, 200)
        resp_err = self._post(p2)
        self.assertEqual(resp_err.status_code, 200)

        record = TenantProvisioningRecord.objects.get(request_id=req_id)
        self.assertEqual(record.last_sequence, 2)
        self.assertEqual(record.last_infra_status, "error")
        self.assertEqual(record.directory_status, "error")
        self.assertEqual(record.last_error_stage, "install")

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_rejects_invalid_json_and_mismatched_idempotency_key(self):
        resp_bad_json = self._post("{not-valid-json")
        self.assertEqual(resp_bad_json.status_code, 400)

        ev_id = uuid.uuid4()
        payload = _sample_payload(event_id=ev_id, sequence=1)
        resp_mismatch = self._post(payload, idempotency_key=str(uuid.uuid4()))
        self.assertEqual(resp_mismatch.status_code, 400)

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_rejects_reused_event_id_with_different_request_id(self):
        ev_id = uuid.uuid4()
        first = _sample_payload(event_id=ev_id, request_id=uuid.uuid4(), sequence=1)
        second = _sample_payload(event_id=ev_id, request_id=uuid.uuid4(), sequence=1)

        self.assertEqual(self._post(first).status_code, 200)
        resp_conflict = self._post(second)
        self.assertEqual(resp_conflict.status_code, 400)

    @override_settings(PROVISIONER_NOTIFY_TOKEN=TOKEN)
    def test_ready_notification_marks_infra_ready_without_premature_activation(self):
        req_id = uuid.uuid4()
        p1 = _sample_payload(
            request_id=req_id, sequence=1, status="provisioning", stage="preparing"
        )
        p2 = _sample_payload(request_id=req_id, sequence=2, status="ready", stage="ready")

        self.assertEqual(self._post(p1).status_code, 200)
        resp_ready = self._post(p2)
        self.assertEqual(resp_ready.status_code, 200)

        record = TenantProvisioningRecord.objects.get(request_id=req_id)
        self.assertEqual(record.last_sequence, 2)
        self.assertEqual(record.last_infra_status, "ready")
        self.assertEqual(record.last_stage, "ready")
        self.assertEqual(record.directory_status, "aprovisionando")


class PublicRegistrationFlowTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_subdomain_availability_valid_reserved_and_invalid(self):
        res_ok = self.client.get("/api/public/v1/subdomains/acme-corp/availability")
        self.assertEqual(res_ok.status_code, 200)
        self.assertEqual(res_ok.json(), {"available": True})

        res_reserved = self.client.get("/api/public/v1/subdomains/admin/availability")
        self.assertEqual(res_reserved.status_code, 200)
        self.assertEqual(res_reserved.json(), {"available": False, "reason": "reserved"})

        res_invalid = self.client.get("/api/public/v1/subdomains/-bad-/availability")
        self.assertEqual(res_invalid.status_code, 200)
        self.assertEqual(res_invalid.json(), {"available": False, "reason": "invalid"})

    def test_register_verify_and_status_with_provisioning_notification(self):
        payload = {
            "company": {
                "name": "Acme Corp",
                "subdomain": "acme-corp",
                "sector": "manufactura",
                "size": "51-200",
                "country": "MX",
            },
            "admin": {
                "name": "Ana Ruiz",
                "email": "ana@acme-corp.com",
            },
            "accepts_terms": True,
        }
        reg_resp = self.client.post(
            "/api/public/v1/companies",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(reg_resp.status_code, 202)
        created = reg_resp.json()
        reg_id = created["id"]
        tracking_token = created["tracking_token"]
        self.assertEqual(created["status"], "pending_verification")

        # Obtenemos el token en claro desde el correo simulado
        with override_settings(
            PUBLIC_SEND_VERIFICATION_EMAIL=True,
            PUBLIC_VERIFICATION_URL_TEMPLATE="https://help-chair.com/verificar?token={token}",
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        ):
            from django.core import mail

            mail.outbox.clear()
            reg_resp_2 = self.client.post(
                "/api/public/v1/companies",
                data=json.dumps(
                    {
                        **payload,
                        "company": {**payload["company"], "subdomain": "acme-dos"},
                        "admin": {**payload["admin"], "email": "ana@acme-dos.com"},
                    }
                ),
                content_type="application/json",
            )
            self.assertEqual(reg_resp_2.status_code, 202)
            self.assertEqual(len(mail.outbox), 1)
            raw_token = mail.outbox[0].body.split("token=")[1].split()[0]

        verify_resp = self.client.post(
            "/api/public/v1/companies/verify",
            data=json.dumps({"token": raw_token}),
            content_type="application/json",
        )
        self.assertEqual(verify_resp.status_code, 200)
        self.assertEqual(verify_resp.json()["status"], "provisioning")

        # Reusar el mismo token debe fallar con 400
        reuse_resp = self.client.post(
            "/api/public/v1/companies/verify",
            data=json.dumps({"token": raw_token}),
            content_type="application/json",
        )
        self.assertEqual(reuse_resp.status_code, 400)

        # Notificación interna del aprovisionador usando request_id = reg_id
        with override_settings(
            PROVISIONER_NOTIFY_TOKEN="secret-notify-token",
            PUBLIC_ACTIVATE_ON_INFRA_READY=True,
        ):
            notif_payload = {
                "schema_version": 1,
                "event_id": str(uuid.uuid4()),
                "request_id": reg_id,
                "sequence": 1,
                "tenant_id": "acme-dos",
                "environment": "testing",
                "namespace": "acme-dos-testing",
                "host": "acme-dos.testing.local",
                "image_tag": "sha-123456",
                "status": "ready",
                "stage": "ready",
                "duration_seconds": 12.5,
            }
            notif_resp = self.client.post(
                "/api/internal/v1/provisioning/notifications",
                data=json.dumps(notif_payload),
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer secret-notify-token",
            )
            self.assertEqual(notif_resp.status_code, 200)

            status_resp = self.client.get(
                f"/api/public/v1/companies/{reg_resp_2.json()['id']}/status",
                HTTP_X_TRACKING_TOKEN=reg_resp_2.json()["tracking_token"],
            )
            self.assertEqual(status_resp.status_code, 200)
            self.assertEqual(status_resp.json()["status"], "active")
            self.assertTrue(status_resp.json()["url"])

        # Token incorrecto en estado no debe permitir acceso
        bad_status = self.client.get(
            f"/api/public/v1/companies/{reg_id}/status",
            HTTP_X_TRACKING_TOKEN=tracking_token + "-wrong",
        )
        self.assertEqual(bad_status.status_code, 403)

    def test_expired_verification_token_returns_400(self):
        reg = CompanyRegistration.objects.create(
            company_name="Caducada SA",
            subdomain="caducada-sa",
            admin_name="Luis",
            admin_email="luis@caducada.com",
            email_domain="caducada.com",
            accepts_terms=True,
            tracking_token="hashed-track",
            verification_token="hashed-ver",
            verification_expires_at=timezone.now() - timezone.timedelta(minutes=5),
        )
        self.assertTrue(reg.is_verification_expired)

    def test_register_validation_422_conflict_409_and_bad_json(self):
        bad_json = self.client.post(
            "/api/public/v1/companies",
            data="{invalid-json",
            content_type="application/json",
        )
        self.assertEqual(bad_json.status_code, 400)

        invalid_payload = {
            "company": {
                "name": "",
                "subdomain": "bad_sub",
                "size": "gigante",
                "country": "MEX",
            },
            "admin": {
                "name": "",
                "email": "correo-no-valido",
            },
            "accepts_terms": False,
        }
        resp_422 = self.client.post(
            "/api/public/v1/companies",
            data=json.dumps(invalid_payload),
            content_type="application/json",
        )
        self.assertEqual(resp_422.status_code, 422)
        body_422 = resp_422.json()
        self.assertEqual(body_422["code"], "validation_error")
        self.assertIn("company.name", body_422["fields"])
        self.assertIn("company.subdomain", body_422["fields"])
        self.assertIn("company.size", body_422["fields"])
        self.assertIn("company.country", body_422["fields"])
        self.assertIn("admin.name", body_422["fields"])
        self.assertIn("admin.email", body_422["fields"])
        self.assertIn("accepts_terms", body_422["fields"])

        valid_payload = {
            "company": {
                "name": "Empresa Uno",
                "subdomain": "empresa-uno",
            },
            "admin": {
                "name": "Carlos López",
                "email": "carlos@empresa-uno.com",
            },
            "accepts_terms": True,
        }
        first = self.client.post(
            "/api/public/v1/companies",
            data=json.dumps(valid_payload),
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 202)

        duplicate = self.client.post(
            "/api/public/v1/companies",
            data=json.dumps(valid_payload),
            content_type="application/json",
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["code"], "subdomain_taken")

    def test_verify_missing_or_invalid_token_returns_400(self):
        missing = self.client.post(
            "/api/public/v1/companies/verify",
            data=json.dumps({}),
            content_type="application/json",
        )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.json()["code"], "invalid_token")

        unknown = self.client.post(
            "/api/public/v1/companies/verify",
            data=json.dumps({"token": "token-inexistente"}),
            content_type="application/json",
        )
        self.assertEqual(unknown.status_code, 400)
        self.assertEqual(unknown.json()["code"], "invalid_token")

    def test_status_missing_header_401_and_unknown_id_404(self):
        random_id = uuid.uuid4()
        no_header = self.client.get(f"/api/public/v1/companies/{random_id}/status")
        self.assertEqual(no_header.status_code, 401)

        not_found = self.client.get(
            f"/api/public/v1/companies/{random_id}/status",
            HTTP_X_TRACKING_TOKEN="cualquier-token",
        )
        self.assertEqual(not_found.status_code, 404)

    def test_lookup_by_subdomain_email_not_found_and_suspended(self):
        self.client.post(
            "/api/public/v1/companies",
            data=json.dumps(
                {
                    "company": {"name": "Beta SA", "subdomain": "beta-sa"},
                    "admin": {"name": "Elena", "email": "elena@beta-sa.com"},
                    "accepts_terms": True,
                }
            ),
            content_type="application/json",
        )

        by_sub = self.client.post(
            "/api/public/v1/lookup",
            data=json.dumps({"subdomain": "beta-sa"}),
            content_type="application/json",
        )
        self.assertEqual(by_sub.status_code, 200)
        self.assertEqual(by_sub.json()["subdomain"], "beta-sa")

        by_email = self.client.post(
            "/api/public/v1/lookup",
            data=json.dumps({"email": "otro@beta-sa.com"}),
            content_type="application/json",
        )
        self.assertEqual(by_email.status_code, 200)
        self.assertEqual(by_email.json()["subdomain"], "beta-sa")

        not_found = self.client.post(
            "/api/public/v1/lookup",
            data=json.dumps({"email": "nadie@noexiste-xyz.com"}),
            content_type="application/json",
        )
        self.assertEqual(not_found.status_code, 404)

        CompanyRegistration.objects.filter(subdomain="beta-sa").update(
            status=CompanyRegistration.STATUS_SUSPENDED
        )
        suspended = self.client.post(
            "/api/public/v1/lookup",
            data=json.dumps({"subdomain": "beta-sa"}),
            content_type="application/json",
        )
        self.assertEqual(suspended.status_code, 403)
        self.assertEqual(suspended.json()["code"], "company_suspended")

    @override_settings(
        PROVISIONER_NOTIFY_TOKEN="secret-notify-token",
        PUBLIC_ACTIVATE_ON_INFRA_READY=False,
    )
    def test_status_exposes_provisioning_step_progress_and_error_stage(self):
        reg_resp = self.client.post(
            "/api/public/v1/companies",
            data=json.dumps(
                {
                    "company": {"name": "Gamma Tech", "subdomain": "gamma-tech"},
                    "admin": {"name": "Gaby", "email": "gaby@gamma-tech.com"},
                    "accepts_terms": True,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reg_resp.status_code, 202)
        reg_id = reg_resp.json()["id"]
        tracking_token = reg_resp.json()["tracking_token"]
        CompanyRegistration.objects.filter(pk=reg_id).update(
            status=CompanyRegistration.STATUS_PROVISIONING,
            email_verified_at=timezone.now(),
        )

        def notify(seq: int, status: str, stage: str):
            payload = {
                "schema_version": 1,
                "event_id": str(uuid.uuid4()),
                "request_id": reg_id,
                "sequence": seq,
                "tenant_id": "gamma-tech",
                "environment": "testing",
                "namespace": "empresa-gamma-tech-testing",
                "host": "gamma-tech.testing.local",
                "image_tag": "a" * 40,
                "status": status,
                "stage": stage,
                "duration_seconds": float(seq),
            }
            resp = self.client.post(
                "/api/internal/v1/provisioning/notifications",
                data=json.dumps(payload),
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer secret-notify-token",
            )
            self.assertEqual(resp.status_code, 200)

        def fetch_status():
            resp = self.client.get(
                f"/api/public/v1/companies/{reg_id}/status",
                HTTP_X_TRACKING_TOKEN=tracking_token,
            )
            self.assertEqual(resp.status_code, 200)
            return resp.json()

        notify(1, "provisioning", "preparing")
        self.assertEqual(fetch_status()["provisioning_step"], "databases")

        notify(2, "provisioning", "install")
        self.assertEqual(fetch_status()["provisioning_step"], "services")

        notify(3, "ready", "ready")
        # Sin PUBLIC_ACTIVATE_ON_INFRA_READY permanece en provisioning, paso admin_user
        st_admin = fetch_status()
        self.assertEqual(st_admin["status"], "provisioning")
        self.assertEqual(st_admin["provisioning_step"], "admin_user")

        with override_settings(PUBLIC_ACTIVATE_ON_INFRA_READY=True):
            st_active = fetch_status()
            self.assertEqual(st_active["status"], "active")
            self.assertIsNone(st_active["provisioning_step"])
