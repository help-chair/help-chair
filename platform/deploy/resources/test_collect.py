"""Pruebas del colector mediante mocks; sin conexión Kubernetes."""

import contextlib
import io
import subprocess
import unittest
from unittest.mock import patch

import collect


def container(cpu="100m", memory="128Mi"):
    return {
        "resources": {
            "requests": {"cpu": cpu, "memory": memory},
            "limits": {"cpu": "500m", "memory": "512Mi"},
        }
    }


class Collector(unittest.TestCase):
    def test_context_is_required_without_any_read(self):
        with (
            patch("sys.argv", ["collect.py"]),
            patch.object(collect, "collect") as gather,
            contextlib.redirect_stderr(io.StringIO()) as errors,
            self.assertRaises(SystemExit) as failure,
        ):
            collect.main()
        self.assertEqual(failure.exception.code, 2)
        self.assertIn("--context", errors.getvalue())
        gather.assert_not_called()

    def test_cli_failure_emits_no_partial_or_raw_output(self):
        for error in (
            ValueError("private-marker"),
            OSError("private-marker"),
            subprocess.TimeoutExpired(["private-marker"], 30),
        ):
            with (
                patch("sys.argv", ["collect.py", "--context", "authorized-fixture"]),
                patch.object(collect, "collect", side_effect=error),
                contextlib.redirect_stdout(io.StringIO()) as output,
                contextlib.redirect_stderr(io.StringIO()) as errors,
                self.assertRaises(SystemExit) as failure,
            ):
                collect.main()
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(errors.getvalue(), "")
            self.assertNotIn("private-marker", str(failure.exception))
            self.assertIn("Medición incompleta", str(failure.exception))

    def test_read_uses_explicit_context_namespace_and_timeouts(self):
        with patch.object(
            collect.subprocess,
            "run",
            return_value=subprocess.CompletedProcess([], 0, '{"items": []}', ""),
        ) as command:
            self.assertEqual(
                collect.read(
                    "kubectl",
                    "authorized-fixture",
                    ["get", "pods", "-n", "testing", "-o", "json"],
                ),
                {"items": []},
            )
        command.assert_called_once_with(
            [
                "kubectl",
                "--context",
                "authorized-fixture",
                "--request-timeout=15s",
                "get",
                "pods",
                "-n",
                "testing",
                "-o",
                "json",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )

    def test_collector_drops_private_fields_and_fails_closed(self):
        pod = {
            "metadata": {"name": "fixture"},
            "spec": {
                "containers": [
                    {
                        "name": "app",
                        "env": [{"private": "synthetic"}],
                        "resources": container()["resources"],
                    }
                ]
            },
            "status": {"phase": "Running"},
        }
        responses = [
            {"items": []},
            {"items": [pod]},
            [],
            [],
            {"items": []},
            {"items": [{"metadata": {"name": "deleted-pod"}}]},
            {"items": []},
        ]
        with patch.object(collect, "read", side_effect=responses) as reader:
            result = collect.collect("kubectl", "authorized-fixture")
            self.assertNotIn("env", str(result))
            self.assertNotIn("synthetic", str(result))
            self.assertEqual(result["metrics"], [])
            self.assertFalse(result["metrics_coverage_complete"])
            self.assertEqual(reader.call_count, 7)
            self.assertIn("testing", reader.call_args.args[2])
            self.assertEqual(
                [call.args[2] for call in reader.call_args_list],
                [
                    ["get", "nodes", "-o", "json"],
                    ["get", "pods", "-n", "testing", "-o", "json"],
                    ["top", "nodes", "--no-headers"],
                    ["top", "pods", "-n", "testing", "--containers", "--no-headers"],
                    ["get", "resourcequota", "-n", "testing", "-o", "json"],
                    [
                        "get",
                        "--raw",
                        "/apis/metrics.k8s.io/v1beta1/namespaces/testing/pods",
                    ],
                    ["get", "pvc", "-n", "testing", "-o", "json"],
                ],
            )
        with (
            patch.object(
                collect.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 1, "", "private"),
            ),
            self.assertRaisesRegex(ValueError, "Lectura Kubernetes fallida"),
        ):
            collect.read("kubectl", "fixture", [])

    def test_tenant_namespace_requires_testing_label_and_rejects_production(self):
        with patch.object(collect, "read") as reader:
            with self.assertRaises(ValueError):
                collect.collect("kubectl", "fixture", "empresa-production")
            reader.assert_not_called()
        with patch.object(collect, "read", return_value={"metadata": {"labels": {}}}):
            with self.assertRaises(ValueError):
                collect.collect("kubectl", "fixture", "empresa-testing")


if __name__ == "__main__":
    unittest.main()
