"""Pruebas reales Helm del tag de testing; sin clúster o publicación."""

import os
import shutil
import subprocess
import unittest
from pathlib import Path

import yaml

CHART = Path(__file__).resolve().parents[1] / "stack"


class TestingImages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helm = os.environ.get("HC94_HELM") or shutil.which("helm")
        if not cls.helm:
            raise RuntimeError("Helm requerido para estas pruebas de integración")

    def render(self, *overrides):
        return subprocess.run(
            [
                self.helm,
                "template",
                "hc-image-test",
                str(CHART),
                "-n",
                "testing",
                "-f",
                str(CHART / "values-testing.yaml"),
                "--set",
                "secrets.create=false",
                *overrides,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )

    def deployments(self, result):
        # No imprimir manifiestos o salida cruda si falla el render.
        self.assertEqual(result.returncode, 0, "Falló el render privado de Helm")
        docs = list(yaml.safe_load_all(result.stdout))
        self.assertFalse(any(d and d.get("kind") == "Secret" for d in docs))
        images = {
            d["metadata"]["name"]: d["spec"]["template"]["spec"]["containers"][0][
                "image"
            ]
            for d in docs
            if d and d.get("kind") == "Deployment"
        }
        self.assertIn("problems", images)
        self.assertIn("knowledge", images)
        return images

    def test_testing_without_explicit_reference_fails(self):
        result = self.render()
        self.assertNotEqual(result.returncode, 0, "Testing aceptó un tag implícito")
        self.assertIn("global.imageTag es obligatorio", result.stderr)

    def test_global_reference_is_explicit_and_not_restricted_to_sha(self):
        for reference in ("0" * 40, "1.2.3"):
            with self.subTest(reference=reference):
                images = self.deployments(
                    self.render("--set-string", "global.imageTag=" + reference)
                )
                self.assertEqual(
                    images["problems"], "ghcr.io/help-chair/hc-problems:" + reference
                )
                self.assertEqual(
                    images["knowledge"], "ghcr.io/help-chair/hc-knowledge:" + reference
                )

    def test_service_reference_preserves_the_other_component(self):
        fallback, own = "0" * 40, "1" * 40
        images = self.deployments(
            self.render(
                "--set-string",
                "global.imageTag=" + fallback,
                "--set-string",
                "serviceOverrides.problems.image.tag=" + own,
            )
        )
        self.assertEqual(images["problems"], "ghcr.io/help-chair/hc-problems:" + own)
        self.assertEqual(
            images["knowledge"], "ghcr.io/help-chair/hc-knowledge:" + fallback
        )


if __name__ == "__main__":
    unittest.main()
