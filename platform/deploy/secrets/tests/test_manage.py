"""Critical safety checks; all secret material is generated ephemerally."""

import argparse
import base64
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

SPEC = importlib.util.spec_from_file_location(
    "manage", Path(__file__).parents[1] / "manage.py"
)
manage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manage)


class SecretTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.password = secrets.token_urlsafe(24) + ":@%"
        self.values = {
            "SECRET_KEY": secrets.token_urlsafe(40),
            "POSTGRES_PASSWORD": self.password,
            "DATABASE_URL": f"postgresql://problems:{quote(self.password, safe='')}@problems-db:5432/problems",
        }
        self.path = Path(self.temp.name) / "runtime.env"
        self.save()
        self.args = argparse.Namespace(
            context="local",
            tenant="empresa-a",
            environment="testing",
            namespace="empresa-a-testing",
            service="problems",
            profile="runtime",
            env_file=str(self.path),
            directory=None,
            validate_only=False,
            rotate=False,
            resource_version=None,
        )

    def save(self):
        self.path.write_text(
            "\n".join(f"{k}={v}" for k, v in self.values.items()), encoding="utf-8"
        )
        self.path.chmod(0o600)

    def run_safe(self, existing):
        output = io.StringIO()
        with patch.object(manage, "kubectl", side_effect=[existing, {}]) as call:
            with contextlib.redirect_stdout(output):
                manage.execute(self.args)
        for value in self.values.values():
            self.assertNotIn(value, output.getvalue())
        return call

    def test_create_uses_namespace_and_preserves_encoded_password(self):
        call = self.run_safe({})
        manifest = call.call_args.kwargs["payload"]
        self.assertEqual(manifest["metadata"]["namespace"], self.args.namespace)
        self.assertEqual(
            base64.b64decode(manifest["data"]["POSTGRES_PASSWORD"]).decode(),
            self.password,
        )
        self.assertEqual(call.call_args.args[1:], ("create", "-f", "-"))

    def test_validate_never_accesses_cluster(self):
        self.args.validate_only = True
        with (
            patch.object(manage, "kubectl") as call,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            manage.execute(self.args)
        call.assert_not_called()

    def test_namespace_mismatch_and_private_jwt_distribution_rejected(self):
        self.args.namespace = "empresa-b-testing"
        with self.assertRaises(ValueError):
            manage.execute(self.args)
        self.args.namespace = "empresa-a-testing"
        self.args.profile = "jwt"
        with self.assertRaises(ValueError):
            manage.execute(self.args)

    def test_missing_unknown_duplicate_and_wrong_database_rejected(self):
        for content in ("SECRET_KEY=", "UNKNOWN=x", "SECRET_KEY=x\nSECRET_KEY=y"):
            self.path.write_text(content)
            with self.assertRaises(ValueError):
                manage.read_values(self.args)
        self.values["DATABASE_URL"] = self.values["DATABASE_URL"].replace(
            "problems-db", "knowledge-db"
        )
        self.save()
        with self.assertRaises(ValueError):
            manage.read_values(self.args)

    def existing(self):
        return self.run_safe({}).call_args.kwargs["payload"]

    def test_idempotence_and_implicit_rotation_blocked(self):
        existing = self.existing()
        with patch.object(manage, "kubectl", return_value=existing) as call:
            with contextlib.redirect_stdout(io.StringIO()):
                manage.execute(self.args)
            self.assertEqual(call.call_count, 1)
        existing["data"]["SECRET_KEY"] = base64.b64encode(
            secrets.token_bytes(16)
        ).decode()
        with patch.object(manage, "kubectl", return_value=existing) as call:
            with self.assertRaises(ValueError):
                manage.execute(self.args)
            self.assertEqual(call.call_count, 1)

    def test_rotation_requires_version_and_preserves_metadata(self):
        existing = self.existing()
        existing["metadata"]["resourceVersion"] = "7"
        self.args.rotate = True
        self.args.resource_version = "7"
        call = self.run_safe(existing)
        self.assertEqual(call.call_args.args[1:], ("replace", "-f", "-"))
        self.assertEqual(
            call.call_args.kwargs["payload"]["metadata"]["resourceVersion"], "7"
        )
        self.args.resource_version = "6"
        with patch.object(manage, "kubectl", return_value=existing) as call:
            with self.assertRaises(ValueError):
                manage.execute(self.args)
            self.assertEqual(call.call_count, 1)

    def test_other_tenant_and_helm_secrets_cannot_be_overwritten(self):
        existing = self.existing()
        for labels in ({}, {manage.PREFIX + "tenant": "empresa-b"}):
            existing["metadata"]["labels"] = labels
            with patch.object(manage, "kubectl", return_value=existing):
                with self.assertRaises(ValueError):
                    manage.execute(self.args)

    def test_subprocess_secrets_only_on_stdin_errors_suppressed(self):
        payload = {"data": self.values}
        with patch.object(manage.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = self.password
            with self.assertRaises(ValueError) as error:
                manage.kubectl(self.args, "create", "-f", "-", payload=payload)
            self.assertNotIn(self.password, str(error.exception))
            self.assertNotIn(self.password, str(run.call_args.args))
            self.assertEqual(json.loads(run.call_args.kwargs["input"]), payload)

    def test_private_permissions(self):
        if manage.os.name != "posix":
            self.skipTest("POSIX permissions require Linux")
        self.path.chmod(0o644)
        with self.assertRaises(ValueError):
            manage.read_values(self.args)

    def test_kubectl_creation_accepts_plain_confirmation(self):
        with patch.object(manage.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "secret/problems-secret created\n"
            self.assertEqual(
                manage.kubectl(self.args, "create", "-f", "-", payload={}), {}
            )

    def test_jwt_multiline_file_preserved(self):
        self.args.profile = "jwt"
        self.args.service = "access"
        self.args.directory = self.temp.name
        self.args.env_file = None
        value = secrets.token_urlsafe(30) + "\n" + secrets.token_urlsafe(30) + "\n"
        path = Path(self.temp.name) / "JWT_PRIVATE_KEY"
        path.write_text(value)
        path.chmod(0o600)
        self.assertEqual(manage.read_values(self.args), {"JWT_PRIVATE_KEY": value})


if __name__ == "__main__":
    unittest.main()
