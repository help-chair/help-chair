"""Critical controller and transport checks; no business credentials or shared cluster."""

import argparse
import copy
import importlib.util
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

import yaml

DIRECTORY = Path(__file__).parents[1]
sys.path.insert(0, str(DIRECTORY))
SPEC = importlib.util.spec_from_file_location(
    "provision", DIRECTORY / "tenant_provision.py"
)
provision = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(provision)
support = sys.modules["provision_support"]

REFS = {"problems-secret": {"SECRET_KEY", "POSTGRES_PASSWORD", "DATABASE_URL"}}
DOCS = [
    {
        "kind": "Deployment",
        "metadata": {"name": "problems"},
        "spec": {"image": "controlled"},
    },
    {
        "kind": "StatefulSet",
        "metadata": {"name": "problems-db"},
        "spec": {
            "template": {
                "spec": {
                    "containers": [
                        {
                            "env": [
                                {"name": "POSTGRES_USER", "value": "problems"},
                                {"name": "POSTGRES_DB", "value": "problems"},
                                {
                                    "name": "POSTGRES_PASSWORD",
                                    "valueFrom": {
                                        "secretKeyRef": {"name": "problems-secret"}
                                    },
                                },
                            ]
                        }
                    ]
                }
            }
        },
    },
]


def options():
    return argparse.Namespace(
        empresa="empresa-a",
        image_tag="a" * 40,
        environment="testing",
        request_id="f8d64114-a1c2-4040-9b3b-01c43179a777",
        context="isolated",
        secret_root=None,
        retry=False,
        notify_url=None,
        notify_token_file=None,
        notify_ca=None,
        allow_local_notify=False,
    )


class Memory:
    aliases = {"configmap": "ConfigMap", "secret": "Secret", "lease": "Lease"}

    def __init__(self):
        self.namespace = "empresa-a-testing"
        self.objects = {}
        self.version = 0
        self.installs = self.upgrades = 0
        self.release = None
        self.fail_install = False

    def get(self, kind, name):
        return copy.deepcopy(self.objects.get((self.aliases.get(kind, kind), name), {}))

    def save(self, obj, exists=False):
        obj = copy.deepcopy(obj)
        key = obj["kind"], obj["metadata"]["name"]
        old = self.objects.get(key)
        if bool(old) != exists or (
            old
            and obj["metadata"].get("resourceVersion")
            != old["metadata"]["resourceVersion"]
        ):
            raise ValueError("Conflict")
        self.version += 1
        obj["metadata"]["resourceVersion"] = str(self.version)
        self.objects[key] = obj
        return copy.deepcopy(obj)

    def call(self, *args, obj=None):
        if args[0] == "get":
            return json.dumps({"items": []})
        return ""

    def command(self, argv, payload=None):
        if argv[:2] == ["helm", "list"]:
            if self.release and "--selector" in argv:
                required = dict(
                    v.split("=", 1)
                    for v in argv[argv.index("--selector") + 1].split(",")
                )
                if any(self.release["labels"].get(k) != v for k, v in required.items()):
                    return "[]"
            return json.dumps([{"name": self.namespace}] if self.release else [])
        if argv[:2] == ["helm", "status"]:
            return json.dumps(self.release)
        if argv[:3] == ["helm", "get", "manifest"]:
            return yaml.safe_dump_all(self.release["manifest"])
        if argv[:2] in (["helm", "install"], ["helm", "upgrade"]):
            self.installs += argv[1] == "install"
            self.upgrades += argv[1] == "upgrade"
            self.release = {
                "labels": dict(
                    v.split("=", 1) for v in argv[argv.index("--labels") + 1].split(",")
                ),
                "info": {"status": "failed" if self.fail_install else "deployed"},
                "manifest": copy.deepcopy(DOCS),
            }
            if self.fail_install:
                raise ValueError("controlled failure")
        return ""


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.args = options()
        self.cluster = Memory()
        self.digest = provision.manifest_digest(DOCS)
        self.tenant = SimpleNamespace(
            command=self.cluster.command, CHART=Path("/unused")
        )
        self.patcher = patch.object(provision, "tenant", self.tenant)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def run_controller(self):
        return provision.Provisioner(
            self.args, self.cluster, self.digest, "empresa-a.example.test"
        ).run(DOCS, REFS, [])

    def test_ready_replay_preserves_credentials_and_does_not_reinstall(self):
        first = self.run_controller()
        data = self.cluster.get("secret", "problems-secret")["data"]
        second = self.run_controller()
        self.assertTrue(first["notification_pending"])
        self.assertEqual(second["status"], "ready")
        self.assertEqual(self.cluster.installs, 1)
        self.assertEqual(self.cluster.upgrades, 0)
        self.assertEqual(data, self.cluster.get("secret", "problems-secret")["data"])

    def test_failed_release_requires_explicit_retry_and_keeps_secret(self):
        self.cluster.fail_install = True
        with self.assertRaises(ValueError):
            self.run_controller()
        data = self.cluster.get("secret", "problems-secret")["data"]
        state = json.loads(
            self.cluster.get("configmap", "tenant-provision-state")["data"][
                "state.json"
            ]
        )
        self.assertEqual(state["status"], "error")
        with self.assertRaises(ValueError):
            self.run_controller()
        self.args.retry = True
        self.cluster.fail_install = False
        self.assertEqual(self.run_controller()["status"], "ready")
        self.assertEqual(self.cluster.upgrades, 1)
        self.assertEqual(data, self.cluster.get("secret", "problems-secret")["data"])

    def test_lost_database_secret_never_regenerated_on_retry(self):
        self.run_controller()
        del self.cluster.objects[("Secret", "problems-secret")]
        self.args.retry = True
        with self.assertRaises(ValueError):
            self.run_controller()
        self.assertFalse(self.cluster.get("secret", "problems-secret"))
        self.assertEqual(self.cluster.installs, 1)

    def test_disappeared_release_is_not_recreated_as_empty_installation(self):
        self.run_controller()
        self.cluster.release = None
        self.args.retry = True
        with self.assertRaises(ValueError):
            self.run_controller()
        self.assertEqual(self.cluster.installs, 1)

    def test_manifest_or_request_drift_rejected(self):
        self.run_controller()
        self.cluster.release["manifest"][0]["spec"]["image"] = "changed"
        with self.assertRaises(ValueError):
            self.run_controller()
        self.assertEqual(self.cluster.upgrades, 0)
        self.args.request_id = "dec7f373-148a-44d2-991d-44e98b0fce55"
        with self.assertRaises(ValueError):
            self.run_controller()

    def test_same_name_release_without_provenance_is_not_accepted(self):
        self.run_controller()
        self.cluster.release["labels"] = {}
        with self.assertRaises(ValueError):
            self.run_controller()
        self.assertEqual(self.cluster.upgrades, 0)

    def test_outbox_persists_then_drains_only_after_ack(self):
        self.run_controller()
        with patch.object(provision, "deliver", return_value=False):
            self.assertTrue(self.run_controller()["notification_pending"])
        with patch.object(provision, "deliver", return_value=True) as deliver:
            self.assertFalse(self.run_controller()["notification_pending"])
            self.assertEqual(deliver.call_count, 2)
        self.assertEqual(self.cluster.installs, 1)

    def test_lock_exclusion_and_stale_release_cas(self):
        expected = support.labels(self.args)
        lease = support.lock(self.cluster, expected, "holder-a")
        with self.assertRaises(ValueError):
            support.lock(self.cluster, expected, "holder-b")
        changed = copy.deepcopy(lease)
        changed["spec"]["holderIdentity"] = "holder-b"
        self.cluster.save(changed, True)
        with self.assertRaises(ValueError):
            support.unlock(self.cluster, lease)
        self.assertEqual(
            self.cluster.get("lease", "tenant-provision-lock")["spec"][
                "holderIdentity"
            ],
            "holder-b",
        )

    def test_private_source_cannot_select_foreign_database_or_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / self.cluster.namespace
            root.mkdir(mode=0o700)
            password = secrets.token_hex(24)
            source = root / "problems-secret.env"
            source.write_text(
                f"SECRET_KEY={secrets.token_urlsafe(40)}\nPOSTGRES_PASSWORD={password}\nDATABASE_URL=postgresql://problems:{password}@foreign-db:5432/problems\n"
            )
            source.chmod(0o600)
            self.args.secret_root = directory
            with self.assertRaises(ValueError):
                support.prepare_secrets(self.cluster, self.args, REFS, DOCS)
            self.assertFalse(self.cluster.get("secret", "problems-secret"))
            with self.assertRaises(ValueError):
                support.prepare_secrets(
                    self.cluster, self.args, {"../other": {"PASSWORD"}}, DOCS
                )

    def test_two_tenants_get_distinct_generated_secrets(self):
        self.run_controller()
        other = Memory()
        other.namespace = "empresa-b-testing"
        self.args.empresa = "empresa-b"
        support.prepare_secrets(other, self.args, REFS, DOCS)
        self.assertNotEqual(
            self.cluster.get("secret", "problems-secret")["data"],
            other.get("secret", "problems-secret")["data"],
        )


class NotificationTests(unittest.TestCase):
    def test_ack_redirect_and_plain_http_restrictions(self):
        events = []
        mode = ["ack"]

        class Receiver(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(
                    self.rfile.read(int(self.headers["Content-Length"]))
                )
                events.append(payload)
                if mode[0] == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "/other")
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "accepted": True,
                            "event_id": payload["event_id"],
                            "request_id": payload["request_id"]
                            if mode[0] == "ack"
                            else "wrong",
                        }
                    ).encode()
                )

        server = HTTPServer(("127.0.0.1", 0), Receiver)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "token"
            path.write_text(secrets.token_urlsafe(32))
            path.chmod(0o600)
            args = options()
            args.notify_url = f"http://127.0.0.1:{server.server_port}/events"
            args.notify_token_file = str(path)
            payload = {"event_id": "controlled-event", "request_id": args.request_id}
            with self.assertRaises(ValueError):
                support.deliver(args, payload)
            args.allow_local_notify = True
            with patch.dict(
                "os.environ", {"HTTP_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}
            ):
                self.assertTrue(support.deliver(args, payload))
            mode[0] = "mismatch"
            self.assertFalse(support.deliver(args, payload))
            mode[0] = "redirect"
            with self.assertRaises(HTTPError):
                support.deliver(args, payload)
            self.assertEqual(len(events), 3)


class LiveEvidenceTests(unittest.TestCase):
    def test_failed_build_cannot_reuse_a_previous_provisioning_error(self):
        from run_provisioning_e2e import ValidationError, validate_result

        state = {
            "attempt": 1,
            "version": "2",
            "status": "error",
            "failed_stage": "install",
        }
        with self.assertRaisesRegex(ValidationError, "ATTEMPT_NOT_ADVANCED"):
            validate_result("error", "FAILURE", state, {"attempt": 1, "version": "2"})
        state.update(attempt=2, version="3")
        validate_result("error", "FAILURE", state, {"attempt": 1, "version": "2"})
        state["failed_stage"] = "secrets"
        with self.assertRaisesRegex(ValidationError, "INSTALL_FAILURE"):
            validate_result("error", "FAILURE", state, {"attempt": 1, "version": "2"})

    def test_replay_detects_a_new_helm_configmap_revision_and_changed_credentials(self):
        from run_provisioning_e2e import ValidationError, validate_baseline

        baseline = {
            "request_id": "qa",
            "secrets": {"runtime": {"uid": "1", "version": "2"}},
            "pvcs": {"db": "3"},
            "helm_revisions": ["configmap/release.v1"],
        }
        state = copy.deepcopy(baseline)
        validate_baseline(state, baseline, True)
        state["helm_revisions"].append("configmap/release.v2")
        with self.assertRaisesRegex(ValidationError, "REINSTALLED"):
            validate_baseline(state, baseline, True)
        state["secrets"]["runtime"]["version"] = "4"
        with self.assertRaisesRegex(ValidationError, "PERSISTENCE_CHANGED"):
            validate_baseline(state, baseline, False)


if __name__ == "__main__":
    unittest.main()
