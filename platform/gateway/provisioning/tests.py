import json
import tempfile
import uuid
from pathlib import Path

from django.test import Client, TestCase, override_settings

from provisioning.models import ProvisioningNotification, TenantProvisioningRecord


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
