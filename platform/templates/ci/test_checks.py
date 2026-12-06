"""Pruebas offline del runner acotado; sin Jenkins, credenciales o publicación."""

import contextlib
import io
import json
import os
import secrets
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import checks as runner


class Checks(unittest.TestCase):
    def test_events_requires_timescaledb_without_changing_other_databases(self):
        for component in ("events", "knowledge"):
            calls = []

            def execute(args, cwd, env, calls=calls, **kwargs):
                calls.append(args)
                if args[1] == "run":
                    raise RuntimeError("offline stop after image selection")
                return ""

            with (
                patch.object(runner, "engine", return_value="podman"),
                patch.object(runner.shutil, "which", return_value="uv"),
                patch.object(runner, "run", side_effect=execute),
                self.assertRaises(RuntimeError),
            ):
                runner.checks(component, "test")
            expected = (
                runner.EVENTS_DATABASE_IMAGE
                if component == "events"
                else "docker.io/library/postgres:16"
            )
            self.assertEqual(calls[0][-1], expected)

    def test_no_operator_runtime_or_registry_inheritance(self):
        names = (
            "GHCR_TOKEN",
            "SECRET_KEY",
            "DATABASE_URL",
            "ALLOWED_HOSTS",
            "JWKS_URL",
            "JWT_ISSUER",
            "EMPRESA_ID",
        )
        operator_env = {name: secrets.token_urlsafe(24) for name in names}
        with patch.dict(
            os.environ,
            operator_env,
            clear=True,
        ):
            self.assertEqual(runner.safe_env(), {})

    def test_frontend_failure_retains_safe_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "frontend"
            (directory / "coverage").mkdir(parents=True)

            def execute(args, cwd, env):
                if "test:coverage" in args:
                    (directory / "coverage/coverage-summary.json").write_text(
                        json.dumps({"total": {"lines": {"covered": 5, "total": 10}}})
                    )
                    raise RuntimeError("offline Vitest failure")

            with (
                patch.object(runner, "ROOT", root),
                patch.object(runner, "run", side_effect=execute),
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaises(RuntimeError),
            ):
                runner.checks("frontend", "test")
            self.assertIn(
                "50.00%", (root / ".ci-reports/frontend/coverage.txt").read_text()
            )

    def test_pg_cleanup_after_start_failure_both_engines(self):
        for tool in ("podman", "docker"):
            calls = []

            def execute(args, cwd, env, calls=calls, **kwargs):
                calls.append(args)
                if args[1] == "run":
                    raise RuntimeError("offline start failure")
                return ""

            with (
                patch.object(runner, "engine", return_value=tool),
                patch.object(runner.shutil, "which", return_value="uv"),
                patch.object(runner, "run", side_effect=execute),
                self.assertRaises(RuntimeError),
            ):
                runner.checks("knowledge", "test")
            self.assertEqual(calls[-1][:4], [tool, "rm", "-f", "-v"])

    def test_pg_cleanup_after_test_failure_and_safe_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "services/knowledge"
            directory.mkdir(parents=True)
            calls = []

            def execute(args, cwd, env, *private, **kwargs):
                calls.append(args)
                if args[1] == "port":
                    return "127.0.0.1:54321"
                if args[0] == "make":
                    self.assertTrue(env["DATABASE_URL"].startswith("postgresql://"))
                    self.assertNotIn(env["SECRET_KEY"], str(args))
                    (directory / "coverage-ci.json").write_text(
                        json.dumps(
                            {"totals": {"covered_lines": 8, "num_statements": 10}}
                        )
                    )
                    raise RuntimeError("offline test failure")
                return ""

            with (
                patch.object(runner, "ROOT", root),
                patch.object(runner, "engine", return_value="podman"),
                patch.object(runner.shutil, "which", return_value="uv"),
                patch.object(
                    runner.subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess([], 0),
                ),
                patch.object(runner, "run", side_effect=execute),
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaises(RuntimeError),
            ):
                runner.checks("knowledge", "test")
            self.assertEqual(calls[-1][:4], ["podman", "rm", "-f", "-v"])
            self.assertFalse((directory / "coverage-ci.json").exists())
            self.assertIn(
                "80.00%", (root / ".ci-reports/knowledge/coverage.txt").read_text()
            )

    def test_failures_propagate_and_output_redacts(self):
        with (
            contextlib.redirect_stdout(io.StringIO()) as output,
            self.assertRaises(RuntimeError),
        ):
            runner.run(
                ["python3", "-c", "print('offline-marker'); exit(9)"],
                runner.ROOT,
                runner.safe_env(),
                ("offline-marker",),
            )
        self.assertNotIn("offline-marker", output.getvalue())
        self.assertIn("REDACTED", output.getvalue())

    def test_no_build_or_publication_phase_is_exposed(self):
        for phase in ("build", "push", "cleanup"):
            with (
                patch("sys.argv", ["checks.py", "knowledge", phase]),
                patch.object(runner, "checks") as execute,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                runner.main()
            execute.assert_not_called()
        for component, phase in (("../other", "test"), ("knowledge", "push")):
            with (
                patch.object(runner, "run") as execute,
                self.assertRaises(RuntimeError),
            ):
                runner.checks(component, phase)
            execute.assert_not_called()

    def test_explicit_six_fields_and_cleanup_on_success_or_missing_coverage(self):
        names = (
            "SECRET_KEY",
            "DATABASE_URL",
            "ALLOWED_HOSTS",
            "JWKS_URL",
            "JWT_ISSUER",
            "EMPRESA_ID",
        )
        for has_report in (True, False):
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                directory = root / "services/knowledge"
                directory.mkdir(parents=True)
                calls = []
                operator_env = {
                    name: secrets.token_urlsafe(24) for name in (*names, "GHCR_TOKEN")
                }

                def execute(
                    args,
                    cwd,
                    env,
                    private=(),
                    calls=calls,
                    has_report=has_report,
                    directory=directory,
                    operator_env=operator_env,
                    **kwargs,
                ):
                    calls.append(args)
                    if args[1] == "port":
                        return "127.0.0.1:54321"
                    if args[0] == "make":
                        self.assertNotIn("GHCR_TOKEN", env)
                        for name in names:
                            self.assertTrue(env[name])
                            self.assertTrue(
                                env[name] != operator_env[name], "No heredar valores"
                            )
                            self.assertFalse(
                                env[name] in str(args), "No secretos en argumentos"
                            )
                            self.assertTrue(
                                env[name] in private, "Campo de ensayo no redactado"
                            )
                        if has_report:
                            (directory / "coverage-ci.json").write_text(
                                json.dumps(
                                    {
                                        "totals": {
                                            "covered_lines": 8,
                                            "num_statements": 10,
                                        }
                                    }
                                )
                            )
                    return ""

                with (
                    patch.object(runner, "ROOT", root),
                    patch.object(runner, "engine", return_value="podman"),
                    patch.object(runner.shutil, "which", return_value="uv"),
                    patch.object(runner, "run", side_effect=execute),
                    patch.object(
                        runner.subprocess,
                        "run",
                        return_value=subprocess.CompletedProcess([], 0),
                    ),
                    patch.dict(
                        os.environ,
                        operator_env,
                    ),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    if has_report:
                        runner.checks("knowledge", "test")
                    else:
                        with self.assertRaisesRegex(RuntimeError, "Suite sin reporte"):
                            runner.checks("knowledge", "test")
                self.assertEqual(calls[-1][:4], ["podman", "rm", "-f", "-v"])
                self.assertFalse((directory / "coverage-ci.json").exists())
                self.assertEqual(
                    (root / ".ci-reports/knowledge/coverage.txt").exists(), has_report
                )

    def test_env_file_is_rejected_before_commands(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "services/knowledge"
            directory.mkdir(parents=True)
            (directory / ".env").touch()
            with (
                patch.object(runner, "ROOT", root),
                patch.object(runner, "run") as execute,
                self.assertRaisesRegex(RuntimeError, "Retirar .env"),
            ):
                runner.checks("knowledge", "test")
            execute.assert_not_called()

    def test_empty_coverage_and_invalid_engine_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError, "No hay líneas"):
            runner.summary("knowledge", 0, 0)
        with (
            patch.dict(os.environ, {"CI_CONTAINER": "invalid"}),
            self.assertRaises(RuntimeError),
        ):
            runner.engine()


if __name__ == "__main__":
    unittest.main()
