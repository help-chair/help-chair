"""Pruebas sintéticas del presupuesto; sin clúster ni integración Helm."""

import unittest
from copy import deepcopy

import budget


def container(cpu="100m", memory="128Mi"):
    return {
        "resources": {
            "requests": {"cpu": cpu, "memory": memory},
            "limits": {"cpu": "500m", "memory": "512Mi"},
        }
    }


class Calculations(unittest.TestCase):
    def test_units(self):
        self.assertEqual(budget.quantity("1", "cpu"), 1000)
        self.assertEqual(budget.quantity("1000000n", "cpu"), 1)
        self.assertEqual(budget.quantity("1Gi", "memory"), 1024**3)
        self.assertNotEqual(budget.quantity("1G", "memory"), 1024**3)
        for value in ("-1", "secret", "1Zi"):
            with self.assertRaises(ValueError):
                budget.quantity(value, "memory")

    def test_sequential_init_and_sidecar(self):
        spec = {
            "containers": [container(), container()],
            "initContainers": [container("300m")],
            "overhead": {"cpu": "10m", "memory": "1Mi"},
        }
        self.assertEqual(budget.pod_budget(spec, "requests", "cpu"), 310)
        spec["initContainers"].insert(0, container("50m"))
        spec["initContainers"][0]["restartPolicy"] = "Always"
        self.assertEqual(budget.pod_budget(spec, "requests", "cpu"), 360)

    def test_capacity_uses_reserve_and_cpu_bound(self):
        demand = {"requests.cpu": 675, "requests.memory": 1728 * 1024**2}
        self.assertEqual(
            budget.capacity(
                demand, {"cpu": "2", "memory": "8Gi"}, {"cpu": "1", "memory": "2Gi"}
            ),
            1,
        )
        with self.assertRaises(ValueError):
            budget.capacity(
                demand, {"cpu": "1", "memory": "1Gi"}, {"cpu": "2", "memory": "0"}
            )

    def test_replicas_and_surge(self):
        doc = {
            "kind": "Deployment",
            "metadata": {"name": "fixture"},
            "spec": {
                "replicas": 5,
                "template": {"spec": {"containers": [container()]}},
            },
        }
        rows = budget.inventory([doc])
        self.assertEqual(budget.totals(rows)["pods"], 5)
        self.assertEqual(budget.totals(rows, True)["pods"], 7)
        invalid = deepcopy(doc)
        invalid["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"] = {}
        with self.assertRaises(ValueError):
            budget.inventory([invalid])
        invalid = deepcopy(doc)
        invalid["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"][
            "cpu"
        ] = "2"
        with self.assertRaises(ValueError):
            budget.inventory([invalid])

    def test_unknown_workloads_rejected(self):
        for kind in ("DaemonSet", "CronJob", "Pod", "ReplicaSet"):
            with self.assertRaises(ValueError):
                budget.inventory([{"kind": kind}])

    def test_job_parallelism_pvc_and_intersection_of_quotas(self):
        job = {
            "kind": "Job",
            "metadata": {"name": "migrate"},
            "spec": {
                "parallelism": 3,
                "completions": 2,
                "template": {"spec": {"containers": [container()]}},
            },
        }
        demand = budget.totals(budget.inventory([job]), True)
        self.assertEqual(demand["pods"], 2)
        pvc = {
            "kind": "PersistentVolumeClaim",
            "spec": {"resources": {"requests": {"storage": "5Gi"}}},
        }
        self.assertEqual(budget.storage([pvc])["requests.storage"], 5 * 1024**3)
        quotas = [
            {
                "kind": "ResourceQuota",
                "metadata": {"name": name},
                "spec": {"hard": {"pods": value}},
            }
            for name, value in (("legacy", "1"), ("helm", "40"))
        ]
        self.assertEqual(
            [c["fits"] for c in budget.quota_checks(quotas, demand)], [False, True]
        )
        quotas[0]["spec"]["hard"] = {"cpu": "100m"}
        self.assertFalse(budget.quota_checks(quotas, demand)[0]["fits"])


if __name__ == "__main__":
    unittest.main()
