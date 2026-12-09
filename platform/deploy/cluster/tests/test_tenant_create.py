"""Safety and installation orchestration, with no real credentials."""

import argparse
import contextlib
import io
import importlib.util
import json
import os
import tempfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "tenant", Path(__file__).resolve().parents[1] / "tenant_create.py"
)
tenant = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tenant)


def args():
    return argparse.Namespace(
        empresa="empresa-a",
        subdominio="soporte-a",
        domain="example.test",
        environment="testing",
        context="isolated",
        image_tag="a" * 40,
        verified=True,
        plan_only=False,
        values=None,
    )


def fixture():
    return [
        {
            "kind": "NetworkPolicy",
            "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        },
        {"kind": "ResourceQuota"},
        {"kind": "LimitRange"},
        {
            "kind": "Deployment",
            "metadata": {"name": "access"},
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": "app",
                                "env": [
                                    {
                                        "name": "SECRET_KEY",
                                        "valueFrom": {
                                            "secretKeyRef": {
                                                "name": "access-secret",
                                                "key": "SECRET_KEY",
                                            }
                                        },
                                    }
                                ],
                            }
                        ],
                        "initContainers": [{"name": "migrate"}],
                    }
                }
            },
        },
    ]


class TenantCreateTests(unittest.TestCase):
    def test_business_identity_host_and_environment_are_separate(self):
        self.assertEqual(
            tenant.identity(args()), ("empresa-a-testing", "soporte-a.example.test")
        )
        config = tenant.overrides(args(), "soporte-a.example.test")
        self.assertEqual(config["global"]["tenantId"], "empresa-a")
        self.assertFalse(config["seed"]["enabled"])
        self.assertFalse(config["secrets"]["create"])
        self.assertFalse(config["invitations"]["returnLink"])
        self.assertNotIn("smtp", config)
        self.assertTrue(config["defaults"]["externalRuntimeSecret"])
        self.assertIn("soporte-a.example.test", config["defaults"]["allowedHosts"])
        self.assertEqual(config["defaults"]["probes"]["host"], "soporte-a.example.test")

    def test_smtp_overrides_included_only_when_host_provided(self):
        options = args()
        options.smtp_host = "smtp-relay.brevo.com"
        options.smtp_port = "587"
        options.smtp_from = "noreply@empresa-a.example.test"
        options.smtp_secret = "smtp-credentials"
        config = tenant.overrides(options, "soporte-a.example.test")
        self.assertEqual(
            config["smtp"],
            {
                "host": "smtp-relay.brevo.com",
                "port": 587,
                "useTls": True,
                "credentialsSecret": "smtp-credentials",
                "from": "noreply@empresa-a.example.test",
            },
        )

    def test_main_reads_smtp_env_variables(self):
        env = {
            "EMPRESA": "empresa-a",
            "SUBDOMINIO": "soporte-a",
            "BASE_DOMAIN": "example.test",
            "KUBE_CONTEXT": "isolated",
            "IMAGE_TAG": "a" * 40,
            "AMBIENTE": "testing",
            "ALTA_VERIFICADA": "1",
            "TENANT_PLAN_ONLY": "1",
            "SMTP_HOST": "smtp-relay.brevo.com",
            "SMTP_PORT": "587",
            "SMTP_FROM": "noreply@empresa-a.example.test",
            "SMTP_CREDENTIALS_SECRET": "smtp-credentials",
        }
        captured = {}

        def fake_execute(parsed_args):
            captured["args"] = parsed_args

        with (
            patch.dict(os.environ, env, clear=False),
            patch.object(sys, "argv", ["tenant_create.py"]),
            patch.object(tenant, "execute", side_effect=fake_execute),
        ):
            rc = tenant.main()

        self.assertEqual(rc, 0)
        self.assertEqual(captured["args"].smtp_host, "smtp-relay.brevo.com")
        self.assertEqual(captured["args"].smtp_port, "587")
        self.assertEqual(captured["args"].smtp_from, "noreply@empresa-a.example.test")
        self.assertEqual(captured["args"].smtp_secret, "smtp-credentials")

    def test_invalid_metadata_unverified_and_floating_images_rejected(self):
        for key, value in (
            ("empresa", "../other"),
            ("subdominio", "admin"),
            ("subdominio", "ABC"),
            ("domain", "https://example.test"),
            ("image_tag", "latest"),
            ("environment", "dev"),
            ("verified", False),
        ):
            options = args()
            setattr(options, key, value)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                tenant.identity(options)

    def test_missing_isolation_migrations_and_demo_hooks_rejected(self):
        documents = fixture()
        documents[0]["spec"]["policyTypes"] = ["Ingress"]
        with self.assertRaisesRegex(ValueError, "351"):
            tenant.inspect_documents(documents)
        documents = fixture()
        documents[-1]["spec"]["template"]["spec"]["initContainers"] = []
        with self.assertRaises(ValueError):
            tenant.inspect_documents(documents)
        with self.assertRaises(ValueError):
            tenant.inspect_documents(
                fixture() + [{"kind": "Job", "metadata": {"name": "seed-access"}}]
            )

    def test_no_secret_material_in_helm_and_reference_inventory(self):
        refs, deployments = tenant.inspect_documents(fixture())
        self.assertEqual(refs, {"access-secret": {"SECRET_KEY"}})
        self.assertEqual(deployments, ["access"])
        with self.assertRaises(ValueError):
            tenant.inspect_documents(
                fixture()
                + [{"kind": "ConfigMap", "data": {"EMPRESA_ID": "empresa-b"}}],
                "empresa-a",
            )
        for extra in (
            {"kind": "Secret"},
            {"kind": "ConfigMap", "data": {"PROVISIONER_TOKEN": ""}},
        ):
            with self.assertRaises(ValueError):
                tenant.inspect_documents(fixture() + [extra])

    def response(
        self, argv, payload=None, releases=None, occupied=False, keys="SECRET_KEY\n"
    ):
        if argv[0:2] == ["helm", "template"]:
            return tenant.yaml.safe_dump_all(fixture())
        if argv[0:2] == ["helm", "list"]:
            return json.dumps(releases or [])
        if "namespace" in argv and "get" in argv:
            return json.dumps({"status": {"phase": "Active"}})
        if "secret" in argv:
            return keys
        if "get" in argv:
            return json.dumps(
                {"items": [{"metadata": {"name": "existing"}}] if occupied else []}
            )
        return ""

    def execute(self, options=None, **responses):
        with patch.object(
            tenant,
            "command",
            side_effect=lambda argv, payload=None: self.response(
                argv, payload, **responses
            ),
        ) as call:
            with contextlib.redirect_stdout(io.StringIO()):
                tenant.execute(options or args())
        return call

    def test_installs_once_with_wait_and_without_upgrade_or_deletion(self):
        call = self.execute()
        commands = [c.args[0] for c in call.call_args_list]
        install = next(c for c in commands if c[:2] == ["helm", "install"])
        self.assertIn("--wait", install)
        self.assertIn("--wait-for-jobs", install)
        self.assertIn("empresa-a-testing", install)
        self.assertFalse(
            any("upgrade" in c or "delete" in c or "uninstall" in c for c in commands)
        )

    def test_release_existing_resources_and_missing_secret_keys_prevent_install(self):
        for responses in (
            {"releases": [{"name": "existing"}]},
            {"occupied": True},
            {"keys": "OTHER\n"},
        ):
            with (
                self.subTest(responses=responses),
                patch.object(
                    tenant,
                    "command",
                    side_effect=lambda argv, payload=None: self.response(
                        argv, payload, **responses
                    ),
                ) as call,
            ):
                with self.assertRaises(ValueError):
                    tenant.execute(args())
                self.assertFalse(
                    any(
                        c.args[0][:2] == ["helm", "install"]
                        for c in call.call_args_list
                    )
                )

    def test_public_values_are_snapshotted_for_render_and_install(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "company.yaml"
            original.write_text("ingress: {className: testing}\n")
            options = args()
            options.values = str(original)
            call = self.execute(options)
            commands = [c.args[0] for c in call.call_args_list]
            render = commands[0]
            install = next(c for c in commands if c[:2] == ["helm", "install"])
            self.assertNotIn(str(original), render)
            snapshot = next(p for p in render if p.endswith("company.yaml"))
            self.assertIn(snapshot, install)
            self.assertFalse(Path(snapshot).exists())

    def test_plan_only_does_not_access_cluster(self):
        options = args()
        options.plan_only = True
        call = self.execute(options)
        self.assertEqual(call.call_count, 1)

    def test_unused_sensitive_values_also_rejected(self):
        for key in (
            "password",
            "SECRET_KEY",
            "PROVISIONER_TOKEN",
            "DATABASE_URL",
            "JWT_PRIVATE_KEY",
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                tenant.public_values({"unused": {key: ""}})
        tenant.public_values(
            {
                "serviceOverrides": {
                    "access": {
                        "secretEnv": [
                            {
                                "name": "PROVISIONER_TOKEN",
                                "secret": "access-provisioner",
                                "key": "PASSWORD",
                            }
                        ]
                    }
                }
            }
        )


if __name__ == "__main__":
    unittest.main()
