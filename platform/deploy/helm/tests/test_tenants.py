"""Render two companies from the per-company template and check for collisions."""

import base64
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from urllib.parse import urlsplit

import yaml

CHART = Path(__file__).resolve().parents[1] / "stack"
INSTANCE = "app.kubernetes.io/instance"
BASE_DOMAIN = "testing.example.test"
COMPANIES = (("acme", "acme"), ("globex", "globex"))


def helm(namespace, *args, profile="testing", release=None):
    binary = os.environ.get("HC94_HELM") or shutil.which("helm")
    if not binary:
        raise AssertionError("Helm es obligatorio")
    return subprocess.run(
        [
            binary,
            "template",
            release or namespace,
            str(CHART),
            "-n",
            namespace,
            "-f",
            str(CHART / f"values-{profile}.yaml"),
            "--set",
            "global.imageTag=validation",
            "--set",
            f"global.baseDomain={BASE_DOMAIN}",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def company(
    empresa,
    subdomain,
    environment="testing",
    namespace=None,
    profile="testing",
    release=None,
):
    namespace = namespace or "-".join(
        part for part in (f"empresa-{empresa}", environment) if part
    )
    args = [
        "--set-string",
        f"global.empresaId={empresa}",
        "--set-string",
        f"global.subdomain={subdomain}",
        "--set-string",
        f"global.environment={environment}",
    ]
    return helm(namespace, *args, profile=profile, release=release)


def documents(result):
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return [d for d in yaml.safe_load_all(result.stdout) if d]


def secrets(docs):
    return {
        d["metadata"]["name"]: {
            k: base64.b64decode(v).decode() for k, v in d.get("data", {}).items()
        }
        for d in docs
        if d["kind"] == "Secret"
    }


class TenantTemplate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stacks = {
            empresa: documents(company(empresa, subdomain))
            for empresa, subdomain in COMPANIES
        }

    def test_two_companies_render_without_collisions(self):
        keys = [
            (
                d["apiVersion"],
                d["kind"],
                d["metadata"]["namespace"],
                d["metadata"]["name"],
            )
            for docs in self.stacks.values()
            for d in docs
        ]
        self.assertEqual(len(keys), len(set(keys)))
        hosts = []
        for empresa, docs in self.stacks.items():
            self.assertEqual(
                {d["metadata"]["namespace"] for d in docs},
                {f"empresa-{empresa}-testing"},
            )
            ingress = next(d for d in docs if d["kind"] == "Ingress")
            self.assertEqual(ingress["metadata"]["name"], f"empresa-{empresa}")
            self.assertEqual(
                ingress["spec"]["tls"][0]["secretName"], f"empresa-{empresa}-tls"
            )
            hosts.extend(rule["host"] for rule in ingress["spec"]["rules"])
        self.assertEqual(hosts, [f"{sub}.{BASE_DOMAIN}" for _, sub in COMPANIES])

    def test_labels_and_identifiers_locate_each_company(self):
        for empresa, docs in self.stacks.items():
            tenant = f"empresa-{empresa}"
            for d in docs:
                with self.subTest(
                    empresa=empresa, kind=d["kind"], name=d["metadata"]["name"]
                ):
                    self.assertEqual(d["metadata"]["labels"][INSTANCE], tenant)
            configs = [
                d["data"]
                for d in docs
                if d["kind"] == "ConfigMap" and "EMPRESA_ID" in d["data"]
            ]
            self.assertTrue(configs)
            for data in configs:
                self.assertEqual(data["EMPRESA_ID"], tenant)
                self.assertEqual(data["TENANT_ID"], tenant)
                self.assertIn(
                    f"{empresa}.{BASE_DOMAIN}", data["ALLOWED_HOSTS"].split(",")
                )

    def test_each_company_gets_its_own_secrets(self):
        generated = {empresa: secrets(docs) for empresa, docs in self.stacks.items()}
        first, second = (generated[empresa] for empresa, _ in COMPANIES)
        self.assertEqual(set(first), set(second))
        for name in (
            "access-jwt",
            "problems-secret",
            "knowledge-secret",
            "service-account",
        ):
            self.assertIn(name, first)
        self.assertTrue(
            first["access-jwt"]["JWT_PRIVATE_KEY"].startswith(
                "-----BEGIN RSA PRIVATE KEY-----"
            )
        )
        for name, data in first.items():
            for key, value in data.items():
                with self.subTest(secret=name, key=key):
                    self.assertNotEqual(value, second[name][key])
        for stack in generated.values():
            passwords = [
                d["POSTGRES_PASSWORD"]
                for d in stack.values()
                if "POSTGRES_PASSWORD" in d
            ]
            self.assertEqual(len(passwords), len(set(passwords)))
            for service in ("problems", "knowledge"):
                data = stack[f"{service}-secret"]
                url = urlsplit(data["DATABASE_URL"])
                self.assertEqual(url.password, data["POSTGRES_PASSWORD"])
                self.assertEqual(
                    (url.username, url.hostname, url.port),
                    (service, f"{service}-db", 5432),
                )

    def test_environment_is_optional_and_production_keeps_external_secrets(self):
        docs = documents(company("acme", "acme", environment=""))
        self.assertEqual({d["metadata"]["namespace"] for d in docs}, {"empresa-acme"})
        docs = documents(
            company("acme", "acme", environment="production", profile="production")
        )
        self.assertEqual(
            {d["metadata"]["namespace"] for d in docs}, {"empresa-acme-production"}
        )
        self.assertFalse([d for d in docs if d["kind"] == "Secret"])

    def test_invalid_inputs_fail_with_a_clear_message(self):
        cases = (
            (company("acme", "acme", namespace="default"), "-n empresa-acme-testing"),
            (company("acme", ""), "global.subdomain es obligatorio"),
            (company("Acme", "acme", release="mayusculas"), "global.empresaId"),
            (company("empresa-acme", "acme"), "sin el prefijo empresa-"),
            (company("acme", "acme_1"), "global.subdomain"),
            (company("acme", "acme", environment="staging"), "global.environment"),
            (company("a" * 40, "acme", release="largo"), "53 caracteres"),
        )
        for result, message in cases:
            with self.subTest(message=message):
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_without_empresa_id_the_chart_keeps_its_current_names(self):
        docs = documents(helm("empresa-demo"))
        self.assertEqual(
            {d["metadata"]["labels"][INSTANCE] for d in docs}, {"empresa-demo"}
        )
        names = set(secrets(docs))
        self.assertFalse(names & {"access-jwt", "problems-secret", "knowledge-secret"})
        ingress = next(d for d in docs if d["kind"] == "Ingress")
        self.assertEqual(
            ingress["spec"]["rules"][0]["host"], f"empresa-demo.{BASE_DOMAIN}"
        )


if __name__ == "__main__":
    unittest.main()
