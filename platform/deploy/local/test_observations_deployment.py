"""Guardas de aislamiento y orden de arranque; no usa configuración privada."""

import importlib.util
import unittest
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


class ObservationsDeployment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = yaml.safe_load((HERE / "compose.yaml").read_text(encoding="utf-8"))
        cls.override = yaml.safe_load(
            (HERE / "compose.observations.yaml").read_text(encoding="utf-8")
        )

    def test_single_broker_has_persistent_storage_and_private_config(self):
        broker = self.override["services"]["broker"]
        self.assertEqual(broker["command"], ["-c", "/etc/nats/nats.conf"])
        self.assertIn("broker-data:/data", broker["volumes"])
        self.assertIn("broker-data", self.override["volumes"])
        self.assertEqual(
            self.base["services"]["broker"]["command"], ["-js", "-m", "8222"]
        )

    def test_all_existing_broker_clients_switch_to_tls(self):
        for name in (
            "events",
            "events-worker",
            "events-publisher",
            "events-access-consumer",
            "access",
            "access-publisher",
        ):
            with self.subTest(service=name):
                service = self.override["services"][name]
                self.assertEqual(service["environment"]["BROKER_TLS_ENABLED"], "true")
                self.assertEqual(
                    service["environment"]["BROKER_URL"], "tls://broker:4222"
                )
                self.assertTrue(service["volumes"][0]["read_only"])
                self.assertFalse(service["volumes"][0]["bind"]["create_host_path"])

    def test_worker_requires_api_and_successful_separate_provisioner(self):
        services = self.override["services"]
        worker = services["problems-observations"]
        provision = services["problems-provision"]
        self.assertEqual(
            worker["depends_on"]["problems"]["condition"], "service_healthy"
        )
        self.assertEqual(
            worker["depends_on"]["problems-provision"]["condition"],
            "service_completed_successfully",
        )
        self.assertNotEqual(
            worker["volumes"][0]["source"], provision["volumes"][0]["source"]
        )
        for name in (
            "problems-observations",
            "problems-provision",
            "problems-recurrence",
        ):
            environment = services[name]["environment"]
            for key in (
                "SECRET_KEY",
                "ALLOWED_HOSTS",
                "DATABASE_URL",
                "JWKS_URL",
                "JWT_ISSUER",
                "EMPRESA_ID",
            ):
                self.assertEqual(
                    environment[key], "${PROBLEMS_" + key + ":?PROBLEMS_" + key + "}"
                )
        for key in (
            "OBSERVATIONS_NATS_SUBJECT",
            "OBSERVATIONS_NATS_STREAM",
            "OBSERVATIONS_NATS_CONSUMER",
        ):
            self.assertEqual(worker["environment"][key], "${" + key + ":?" + key + "}")

    def test_recurrence_is_manual_and_requires_explicit_policy(self):
        job = self.override["services"]["problems-recurrence"]
        self.assertEqual(job["profiles"], ["recurrence"])
        self.assertEqual(job["command"], ["python", "manage.py", "run_recurrence"])
        for key in ("PATTERNS_THRESHOLD", "PATTERNS_WINDOW_DAYS", "PATTERNS_POLICY"):
            self.assertEqual(job["environment"][key], "${" + key + "-}")

    def test_generated_own_services_require_external_identity_and_database_secrets(
        self,
    ):
        spec = importlib.util.spec_from_file_location(
            "local_generate", HERE / "kube/generate.py"
        )
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        rendered = generator.render_all()
        for name in ("problems", "knowledge"):
            pod = list(yaml.safe_load_all(rendered[name + ".yaml"]))[1]
            app, db = pod["spec"]["containers"]
            for container, keys in (
                (
                    app,
                    (
                        "SECRET_KEY",
                        "DATABASE_URL",
                        "ALLOWED_HOSTS",
                        "JWKS_URL",
                        "JWT_ISSUER",
                        "EMPRESA_ID",
                    ),
                ),
                (db, ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")),
            ):
                env = {item["name"]: item for item in container["env"]}
                for key in keys:
                    self.assertNotIn("value", env[key])
                    self.assertEqual(
                        env[key]["valueFrom"]["secretKeyRef"],
                        {
                            "name": name + "-runtime",
                            "key": key,
                            "optional": False,
                        },
                    )

    def test_secure_plan_b_uses_only_external_secrets_and_separate_jobs_runtime(self):
        spec = importlib.util.spec_from_file_location(
            "local_secure_generate", HERE / "kube/generate.py"
        )
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        files = generator.render_observations()
        self.assertEqual(
            set(files),
            {
                "broker.yaml",
                "problems-provision.yaml",
                "problems-observations.yaml",
                "problems-recurrence.yaml",
            },
        )
        for filename, content in files.items():
            documents = list(yaml.safe_load_all(content))
            self.assertFalse(any(item["kind"] == "Secret" for item in documents))
            pod = documents[-1]
            uid = 1000 if filename == "broker.yaml" else 10001
            self.assertEqual(
                pod["spec"]["securityContext"], {"runAsUser": uid, "runAsGroup": uid}
            )
            if filename != "problems-recurrence.yaml":
                init = pod["spec"]["initContainers"][0]
                self.assertEqual(
                    init["securityContext"], {"runAsUser": 0, "runAsGroup": 0}
                )
                self.assertIn("os.chmod(target/name,0o400)", init["command"][-1])
                self.assertIn("/source", str(init["volumeMounts"]))
            if filename.startswith("problems-"):
                self.assertTrue(pod["spec"]["hostNetwork"])
                self.assertEqual(
                    pod["spec"]["hostAliases"],
                    [{"ip": "127.0.0.1", "hostnames": ["host.containers.internal"]}],
                )
                container = pod["spec"]["containers"][0]
                self.assertEqual(
                    container["envFrom"],
                    [
                        {
                            "secretRef": {
                                "name": "problems-jobs-runtime",
                                "optional": False,
                            }
                        },
                        {
                            "secretRef": {
                                "name": "observations-runtime",
                                "optional": False,
                            }
                        },
                    ],
                )
                self.assertEqual(
                    pod["spec"]["restartPolicy"],
                    "Always" if filename == "problems-observations.yaml" else "Never",
                )
            for volume in pod["spec"].get("volumes", []):
                if "secret" in volume:
                    self.assertEqual(volume["secret"]["defaultMode"], 0o440)


if __name__ == "__main__":
    unittest.main()
