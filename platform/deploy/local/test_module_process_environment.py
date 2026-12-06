"""Valida alcance y nombres del entorno de los módulos propios; no levanta servicios."""

import os
import secrets
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parent / "compose.yaml"
API_FIELDS = (
    "SECRET_KEY",
    "DATABASE_URL",
    "ALLOWED_HOSTS",
    "JWKS_URL",
    "JWT_ISSUER",
    "EMPRESA_ID",
)
DB_FIELDS = ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")


class ModuleProcessEnvironment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))

    def test_own_api_values_only_reference_namespaced_process_names(self):
        for module in ("problems", "knowledge"):
            environment = self.document["services"][module]["environment"]
            for key in API_FIELDS:
                expected = "${" + module.upper() + "_" + key + "-}"
                self.assertTrue(environment.get(key) == expected, module + "/" + key)

    def test_own_database_values_only_reference_namespaced_process_names(self):
        for module in ("problems", "knowledge"):
            environment = self.document["services"][module + "-db"]["environment"]
            for key in DB_FIELDS:
                expected = "${" + module.upper() + "_" + key + "-}"
                self.assertTrue(environment.get(key) == expected, module + "/" + key)

    def test_database_healthchecks_read_container_environment(self):
        services = self.document["services"]
        self.assertTrue(
            services["problems-db"]["entrypoint"]
            == services["knowledge-db"]["entrypoint"]
        )
        for module in ("problems", "knowledge"):
            service = services[module + "-db"]
            self.assertTrue(
                service["command"] == self.document["x-postgres"]["command"]
            )
            test = service["healthcheck"]["test"]
            self.assertTrue("$${POSTGRES_USER}" in test[-1])
            self.assertTrue("$${POSTGRES_DB}" in test[-1])

    def run_guard(self, module, absent=None, empty=False):
        service = self.document["services"][module + "-db"]
        entrypoint = [item.replace("$$", "$") for item in service["entrypoint"]]
        command = service.get("command", ["postgres"])
        self.assertEqual(entrypoint[:2], ["/bin/sh", "-ec"])
        self.assertEqual(entrypoint[-1], "--")
        self.assertTrue(command and command[0] == "postgres")
        with tempfile.TemporaryDirectory(prefix="hc255-guard-test-") as temporary:
            private = Path(temporary)
            stub = private / "docker-entrypoint.sh"
            stub.write_text('#!/bin/sh\n: > "$SENTINEL"\n', encoding="utf-8")
            stub.chmod(0o700)
            sentinel = private / "delegated"
            generated = {key: secrets.token_urlsafe(24) for key in DB_FIELDS}
            env = generated | {
                "PATH": str(private) + os.pathsep + os.defpath,
                "SENTINEL": str(sentinel),
            }
            if absent:
                if empty:
                    env[absent] = ""
                else:
                    del env[absent]
            arguments = entrypoint + command
            self.assertFalse(
                any(value in str(arguments) for value in generated.values())
            )
            result = subprocess.run(
                arguments,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
            self.assertEqual(result.stdout, "")
            self.assertFalse(
                any(value in result.stderr for value in generated.values())
            )
            return result.returncode, result.stderr, sentinel.exists()

    def test_missing_and_empty_password_fail_before_official_entrypoint(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                code, errors, delegated = self.run_guard(
                    "knowledge", "POSTGRES_PASSWORD", empty
                )
                self.assertNotEqual(code, 0)
                self.assertIn("POSTGRES_PASSWORD", errors)
                self.assertFalse(delegated)

    def test_all_db_fields_delegate_with_original_command(self):
        code, errors, delegated = self.run_guard("knowledge")
        self.assertEqual(code, 0)
        self.assertEqual(errors, "")
        self.assertTrue(delegated)


if __name__ == "__main__":
    unittest.main()
