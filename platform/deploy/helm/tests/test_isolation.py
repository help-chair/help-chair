"""Render the isolation policies and check admission budgets, without a cluster."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

CHART = Path(__file__).resolve().parents[1] / "stack"
SPEC = importlib.util.spec_from_file_location(
    "budget", CHART.parents[1] / "resources" / "budget.py"
)
budget = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(budget)


class IsolationRender(unittest.TestCase):
    def render(self, overrides=None, success=True, environment="production"):
        helm = os.environ.get("HC94_HELM") or shutil.which("helm")
        if not helm:
            self.fail("Helm es obligatorio")
        with tempfile.NamedTemporaryFile(mode="w") as file:
            json.dump(overrides or {}, file)
            file.flush()
            result = subprocess.run(
                [
                    helm,
                    "template",
                    "isolation",
                    str(CHART),
                    "-n",
                    "empresa-a-testing",
                    "-f",
                    str(CHART / f"values-{environment}.yaml"),
                    "-f",
                    file.name,
                    "--set",
                    "global.imageTag=validation",
                    "--set",
                    "secrets.create=false",
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        self.assertEqual(
            result.returncode == 0, success, "Resultado de render inesperado"
        )
        return [d for d in yaml.safe_load_all(result.stdout) if d] if success else []

    def test_default_deny_and_explicit_peers_in_both_environments(self):
        for environment in ("testing", "production"):
            docs = self.render(environment=environment)
            policies = {
                d["metadata"]["name"]: d["spec"]
                for d in docs
                if d["kind"] == "NetworkPolicy"
            }
            base = policies["allow-same-namespace-and-ingress"]
            self.assertEqual(set(base["policyTypes"]), {"Ingress", "Egress"})
            self.assertEqual(base["ingress"], [{"from": [{"podSelector": {}}]}])
            self.assertEqual(base["egress"][0], {"to": [{"podSelector": {}}]})
            dns = base["egress"][1]
            self.assertEqual({p["protocol"] for p in dns["ports"]}, {"TCP", "UDP"})
            self.assertEqual({p["port"] for p in dns["ports"]}, {53})
            peer = policies["allow-ingress-controller"]["ingress"][0]["from"]
            self.assertEqual(len(peer), 1)
            self.assertIn("namespaceSelector", peer[0])
            self.assertIn("podSelector", peer[0])

    def test_legacy_broad_access_and_incomplete_exceptions_fail(self):
        for override in (
            {"allowFromNamespaces": ["platform"]},
            {
                "ingressExceptions": [
                    {"podSelector": {"matchLabels": {"app": "access"}}}
                ]
            },
            {"egressExceptions": [{"to": [{"ipBlock": {"cidr": "192.0.2.1/32"}}]}]},
        ):
            self.render({"networkPolicy": override}, success=False)

    def test_explicit_ingress_and_egress_exception_render(self):
        ingress = {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": "access"}},
            "from": [
                {
                    "namespaceSelector": {
                        "matchLabels": {"kubernetes.io/metadata.name": "platform"}
                    },
                    "podSelector": {"matchLabels": {"app": "provisioner"}},
                }
            ],
            "ports": [{"protocol": "TCP", "port": 8002}],
        }
        egress = {
            "to": [{"ipBlock": {"cidr": "192.0.2.1/32"}}],
            "ports": [{"protocol": "TCP", "port": 587}],
        }
        docs = self.render(
            {
                "networkPolicy": {
                    "ingressExceptions": [ingress],
                    "egressExceptions": [egress],
                }
            }
        )
        policies = {
            d["metadata"]["name"]: d["spec"]
            for d in docs
            if d["kind"] == "NetworkPolicy"
        }
        self.assertEqual(
            policies["allow-exception-0"]["podSelector"], ingress["podSelector"]
        )
        self.assertEqual(
            policies["allow-same-namespace-and-ingress"]["egress"][-1], egress
        )

    def test_quota_fits_rollout_plus_seed_jobs_and_storage(self):
        docs = self.render({"seed": {"enabled": True}})
        jobs = [d for d in docs if d["kind"] == "Job"]
        totals = budget.totals(
            budget.inventory([d for d in docs if d["kind"] != "Job"]), True
        )
        quota = next(d for d in docs if d["kind"] == "ResourceQuota")["spec"]["hard"]
        for key in ("requests.cpu", "requests.memory", "limits.cpu", "limits.memory"):
            kind, resource = key.split(".")
            needed = totals[key] + sum(
                budget.pod_budget(j["spec"]["template"]["spec"], kind, resource)
                for j in jobs
            )
            self.assertLessEqual(needed, budget.quantity(quota[key], resource), key)
        self.assertLessEqual(totals["pods"] + len(jobs), int(quota["pods"]))
        pvcs = [d for d in docs if d["kind"] == "PersistentVolumeClaim"]
        self.assertLessEqual(len(pvcs), int(quota["persistentvolumeclaims"]))
        storage = sum(
            budget.quantity(p["spec"]["resources"]["requests"]["storage"], "memory")
            for p in pvcs
        )
        self.assertLessEqual(
            storage, budget.quantity(quota["requests.storage"], "memory")
        )


if __name__ == "__main__":
    unittest.main()
