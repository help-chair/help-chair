"""Administrator delivery safety, without live credentials or email recipients."""

import argparse
import base64
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest

import yaml

DIRECTORY = Path(__file__).parents[1]
sys.path.insert(0, str(DIRECTORY))
SPEC = importlib.util.spec_from_file_location(
    "initialize", DIRECTORY / "admin_initialize.py"
)
admin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(admin)
DOCS = [{"kind": "Deployment", "metadata": {"name": "access"}}]


class Memory:
    def __init__(self, expected):
        self.objects = {
            ("configmap", "tenant-provision-state"): {
                "metadata": {"labels": expected},
                "data": {
                    "state.json": json.dumps(
                        {"status": "ready", "digest": admin.manifest_digest(DOCS)}
                    )
                },
            },
            ("ingress", "empresa-a"): {
                "spec": {"rules": [{"host": "empresa-a.example.test"}]}
            },
            ("deployment", "access"): {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": [
                                {
                                    "name": "app",
                                    "env": [
                                        {
                                            "name": "PROVISIONER_TOKEN",
                                            "valueFrom": {
                                                "secretKeyRef": {
                                                    "name": "access-provisioner",
                                                    "key": "PASSWORD",
                                                }
                                            },
                                        }
                                    ],
                                }
                            ]
                        }
                    }
                }
            },
        }
        self.bootstrap_count = self.mail_count = 0
        self.bootstrap_status = 201
        self.probe_status = 200
        self.mail_ok = True
        self.messages = []
        self.token = secrets.token_urlsafe(32)
        self.context, self.namespace = "isolated", "empresa-a-testing"

    def command(self, argv, payload=None):
        return yaml.safe_dump_all(DOCS)

    def get(self, kind, name):
        return copy.deepcopy(self.objects.get((kind, name), {}))

    def save(self, record, exists=False):
        record = copy.deepcopy(record)
        key = "secret", record["metadata"]["name"]
        old = self.objects.get(key)
        if bool(old) != exists:
            raise ValueError("conflict")
        record["metadata"]["resourceVersion"] = (
            str(int(old["metadata"]["resourceVersion"]) + 1) if old else "1"
        )
        self.objects[key] = record
        return copy.deepcopy(record)

    def call(self, *command, obj=None):
        if obj.get("probe"):
            return json.dumps({"status": self.probe_status})
        if command[-1] == admin.BOOTSTRAP:
            self.bootstrap_count += 1
            return json.dumps(
                {
                    "status": self.bootstrap_status,
                    "body": {
                        "usuario_id": "6bab5bbb-48f4-4356-9983-75be3c1aa175",
                        "token_activacion": self.token,
                        "expira_en": (
                            datetime.now(timezone.utc) + timedelta(hours=1)
                        ).isoformat(),
                    },
                }
            )
        self.mail_count += 1
        self.messages.append(copy.deepcopy(obj))
        return json.dumps({"accepted": self.mail_ok})


class AdminTests(unittest.TestCase):
    def test_event_background_workers_survive_gunicorn_configuration(self):
        chart = DIRECTORY.parent / "helm/stack"
        expected = {
            "events-worker": [
                "python",
                "manage.py",
                "retry_routing",
                "--loop",
                "--interval",
                "5",
            ],
            "events-publisher": ["python", "manage.py", "publish_outbox", "--loop"],
            "events-access-consumer": ["python", "manage.py", "consume_access_events"],
        }
        for environment, web_workers in (
            ("dev", 2),
            ("testing", 2),
            ("production", 2),
            ("testing", 4),
        ):
            with self.subTest(environment=environment, web_workers=web_workers):
                command = [
                    "helm",
                    "template",
                    "events-regression",
                    str(chart),
                    "-f",
                    str(chart / f"values-{environment}.yaml"),
                    "--set",
                    "global.imageTag=" + "0" * 40,
                    "--set",
                    "secrets.create=false",
                ]
                if web_workers != 2:
                    command.extend(
                        ["--set", f"serviceOverrides.events.workers={web_workers}"]
                    )
                result = subprocess.run(
                    command, capture_output=True, text=True, check=True
                )
                docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
                deployments = [doc for doc in docs if doc["kind"] == "Deployment"]
                background = [
                    doc
                    for doc in deployments
                    if doc["metadata"]["name"].startswith("events-")
                    and doc["metadata"]["labels"].get("app.kubernetes.io/component")
                    == "worker"
                ]
                self.assertCountEqual(
                    [doc["metadata"]["name"] for doc in background], expected
                )
                config = next(
                    doc
                    for doc in docs
                    if doc["kind"] == "ConfigMap"
                    and doc["metadata"]["name"] == "events-config"
                )
                self.assertEqual(config["data"]["WEB_CONCURRENCY"], str(web_workers))
                app = next(
                    doc for doc in deployments if doc["metadata"]["name"] == "events"
                )["spec"]["template"]["spec"]["containers"][0]
                for doc in background:
                    worker = doc["spec"]["template"]["spec"]["containers"][0]
                    self.assertEqual(
                        worker["command"], expected[doc["metadata"]["name"]]
                    )
                    self.assertEqual(doc["spec"]["replicas"], 1)
                    self.assertEqual(worker["resources"], app["resources"])
                    self.assertEqual(worker["image"], app["image"])
                    self.assertEqual(worker["envFrom"], app["envFrom"])
                    self.assertEqual(worker["env"], app["env"])

    def test_canonical_chart_has_working_probes_api_workers_and_frontend_port(self):
        result = subprocess.run(
            [
                "helm",
                "template",
                "admin-ci",
                str(DIRECTORY.parent / "helm/stack"),
                "--set",
                "global.imageTag=" + "0" * 40,
                "--set",
                "secrets.create=false",
                "--set",
                "adminActivation.enabled=true",
                "--set",
                "ingress.enabled=true",
                "--set",
                "frontend.externalName=frontend.frontend.svc.cluster.local",
                "--set",
                "defaults.allowedHosts=empresa.example.test",
                "--set",
                "defaults.probes.host=empresa.example.test",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        docs = [d for d in yaml.safe_load_all(result.stdout) if d]
        alias = next(
            d
            for d in docs
            if d["kind"] == "Service" and d["metadata"]["name"] == "frontend"
        )
        self.assertEqual(alias["spec"]["ports"][0]["port"], 8080)
        for doc in docs:
            if doc["kind"] == "ConfigMap" and "WEB_CONCURRENCY" in doc.get("data", {}):
                self.assertGreater(int(doc["data"]["WEB_CONCURRENCY"]), 0)
                self.assertIn(
                    doc["metadata"]["name"].removesuffix("-config"),
                    doc["data"]["ALLOWED_HOSTS"].split(","),
                )
            if doc["kind"] != "Deployment":
                continue
            app = next(
                (
                    c
                    for c in doc["spec"]["template"]["spec"]["containers"]
                    if c["name"] == "app"
                ),
                None,
            )
            if app:
                for probe in ("startupProbe", "readinessProbe", "livenessProbe"):
                    self.assertEqual(
                        app[probe]["httpGet"]["httpHeaders"],
                        [{"name": "Host", "value": "empresa.example.test"}],
                    )
                tokens = [e for e in app["env"] if e["name"] == "PROVISIONER_TOKEN"]
                self.assertEqual(len(tokens), int(doc["metadata"]["name"] == "access"))

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        registration, smtp = root / "registration.json", root / "smtp.env"
        registration.write_text(
            json.dumps(
                {
                    "nombre": "Persona de prueba",
                    "correo": "persona@example.test",
                    "host": "empresa-a.example.test",
                }
            )
        )
        smtp.write_text(
            "SMTP_HOST=mailpit\nSMTP_PORT=1025\nSMTP_SECURITY=plain\nMAIL_FROM=help@example.test\n"
        )
        registration.chmod(0o600)
        smtp.chmod(0o600)
        self.args = argparse.Namespace(
            empresa="empresa-a",
            environment="testing",
            request_id="bd7d0f5a-bbc4-4b52-9043-97e43d6d6c98",
            context="isolated",
            admin_request_file=str(registration),
            admin_smtp_file=str(smtp),
        )
        self.cluster = Memory(admin.labels(self.args))

    def envelope(self):
        record = self.cluster.get("secret", "admin-invitation")
        return json.loads(base64.b64decode(record["data"]["envelope.json"]))

    def test_send_and_replay_do_not_duplicate_admin_or_expose_token_receipt(self):
        self.assertFalse(admin.initialize_locked(self.cluster, self.args)["replayed"])
        self.assertTrue(admin.initialize_locked(self.cluster, self.args)["replayed"])
        self.assertEqual(
            (self.cluster.bootstrap_count, self.cluster.mail_count), (1, 1)
        )
        self.assertNotIn("token", self.envelope())
        self.assertNotIn("correo", self.envelope())
        self.assertEqual(
            self.cluster.messages[0]["link"].split("#")[0],
            "http://empresa-a.example.test/activar",
        )

    def test_smtp_failure_keeps_private_token_and_retries_same_invitation(self):
        self.cluster.mail_ok = False
        with self.assertRaises(ValueError):
            admin.initialize_locked(self.cluster, self.args)
        self.assertEqual(self.envelope()["status"], "pending")
        self.cluster.mail_ok = True
        admin.initialize_locked(self.cluster, self.args)
        self.assertEqual(self.cluster.bootstrap_count, 1)
        self.assertTrue(
            self.cluster.messages[0]["message_id"]
            == self.cluster.messages[1]["message_id"]
        )

    def test_conflict_and_lost_response_require_recovery(self):
        self.cluster.bootstrap_status = 409
        for _ in range(2):
            with self.assertRaises(ValueError):
                admin.initialize_locked(self.cluster, self.args)
        self.assertEqual(self.cluster.bootstrap_count, 1)
        self.assertEqual(self.cluster.mail_count, 0)
        self.assertEqual(self.envelope()["status"], "creating")

    def test_wrong_host_and_failed_probe_do_not_create_ambiguous_marker(self):
        self.cluster.objects[("ingress", "empresa-a")]["spec"]["rules"][0]["host"] = (
            "empresa-b.example.test"
        )
        with self.assertRaises(ValueError):
            admin.initialize_locked(self.cluster, self.args)
        self.cluster.objects[("ingress", "empresa-a")]["spec"]["rules"][0]["host"] = (
            "empresa-a.example.test"
        )
        self.cluster.probe_status = 400
        with self.assertRaises(ValueError):
            admin.initialize_locked(self.cluster, self.args)
        self.assertFalse(self.cluster.get("secret", "admin-invitation"))

    def test_expired_invitation_is_not_sent_or_recreated(self):
        self.cluster.mail_ok = False
        with self.assertRaises(ValueError):
            admin.initialize_locked(self.cluster, self.args)
        envelope = self.envelope()
        envelope["expires_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        ).isoformat()
        record = self.cluster.get("secret", "admin-invitation")
        admin.write_record(self.cluster, record, envelope)
        with self.assertRaises(ValueError):
            admin.initialize_locked(self.cluster, self.args)
        self.assertEqual(self.cluster.bootstrap_count, 1)
        self.assertEqual(self.cluster.mail_count, 1)

    def test_production_rejects_plain_smtp(self):
        with self.assertRaises(ValueError):
            admin.read_smtp(self.args.admin_smtp_file, "production")


if __name__ == "__main__":
    unittest.main()
