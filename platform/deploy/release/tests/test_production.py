"""Despliegue a producción (#360): validación, orden, rollback e imágenes, sin clúster ni GHCR."""

import argparse
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("production", Path(__file__).parents[1] / "production.py")
production = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = production  # dataclass necesita el módulo registrado
SPEC.loader.exec_module(production)

SHA = "a" * 40
OTHER = "b" * 40


def args(tmp, **extra):
    base = dict(
        version="v1.2.0",
        image_tag=SHA,
        approver="admin",
        tenants="empresa-a-production, empresa-b-production",
        build_url="https://jenkins.example.test/job/deploy-production/job/v1.2.0/1/",
        check_url=[],
        skip_frontend=False,
        timeout="15m",
        report=str(Path(tmp) / "report.json"),
    )
    base.update(extra)
    return argparse.Namespace(**base)


class FakeRunner(production.Runner):
    """Simula helm/bash: cada release empieza en la revisión 7 y en estado deployed."""

    def __init__(self, fail=(), status=None, missing=()):
        super().__init__(dry_run=False)
        self.calls = []
        self.fail = list(fail)  # pares (verbo, namespace) que deben fallar
        self.status = status or {}
        self.missing = set(missing)
        self.revision = {}

    def _execute(self, argv, env):
        ns = env.get("SMOKE_NAMESPACE") or argv[argv.index("--namespace") + 1]
        verb = "smoke" if argv[0] == "bash" else argv[1]
        self.calls.append((verb, ns))
        if (verb, ns) in self.fail:
            self.fail.remove((verb, ns))
            return 1, "", f"{verb} falló en {ns}"
        rev = self.revision.setdefault(ns, 7)
        if verb == "status":
            if ns in self.missing:
                return 1, "", "Error: release: not found"
            info = {"version": rev, "info": {"status": self.status.get(ns, "deployed")}}
            return 0, json.dumps(info), ""
        if verb in ("upgrade", "rollback"):
            self.revision[ns] = rev + 1
        return 0, "", ""


def quiet(fn, *a, **kw):
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
        result = fn(*a, **kw)
    return result, out.getvalue()


class Validation(unittest.TestCase):
    def test_version_sha_approver_and_tenants(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in (
                {"version": "1.2.0"},
                {"version": "v1.2"},
                {"version": "v01.2.0"},
                {"image_tag": "abc123"},
                {"image_tag": SHA.upper()},
                {"approver": ""},
                {"approver": "a b"},
                {"tenants": "pendiente"},
                {"tenants": ""},
                {"tenants": "empresa-a-testing"},
                {"tenants": "Empresa-production"},
            ):
                with self.subTest(bad=bad), self.assertRaises(production.ReleaseError) as ctx:
                    a = args(tmp, **bad)
                    production.validate(a)
                    production.build_releases(a)
                self.assertEqual(ctx.exception.code, production.INVALID)

    def test_releases_frontend_first_and_unique_tenants(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = args(tmp, tenants="empresa-a-production empresa-a-production,empresa-b-production")
            names = [r.namespace for r in production.build_releases(a)]
            self.assertEqual(names, ["frontend", "empresa-a-production", "empresa-b-production"])
            a.skip_frontend = True
            self.assertNotIn("frontend", [r.namespace for r in production.build_releases(a)])


class Plan(unittest.TestCase):
    def test_plan_prints_commands_and_runs_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = args(tmp)
            runner = production.Runner(dry_run=True)
            runner._execute = lambda *_: self.fail("plan no debe ejecutar comandos")
            code, out = quiet(production.deploy, a, runner)
            self.assertEqual(code, production.OK)
            self.assertFalse(Path(a.report).exists())
            self.assertIn("--reset-then-reuse-values", out)
            self.assertIn(f"global.imageTag={SHA}", out)
            self.assertIn(f"image.tag={SHA}", out)
            self.assertIn("values-production.yaml", out)
            self.assertIn("'v1.2.0 sha=aaaaaaaaaaaa aprobado por admin build https://", out)
            self.assertIn("SMOKE_NAMESPACE=empresa-b-production bash", out)


class Deploy(unittest.TestCase):
    def run_deploy(self, runner, tmp, url_check=None, **extra):
        a = args(tmp, **extra)
        kwargs = {"url_check": url_check} if url_check else {}
        code, _ = quiet(production.deploy, a, runner, **kwargs)
        return code, json.loads(Path(a.report).read_text(encoding="utf-8"))

    def test_success_order_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner()
            code, report = self.run_deploy(runner, tmp)
            self.assertEqual(code, production.OK)
            verbs = [v for v, _ in runner.calls]
            # todas las comprobaciones antes de tocar nada; smoke después de actualizar todo
            self.assertEqual(verbs[:3], ["status"] * 3)
            self.assertEqual(verbs[3:6], ["upgrade"] * 3)
            self.assertEqual(verbs[6:8], ["smoke"] * 2)
            self.assertNotIn("rollback", verbs)
            self.assertEqual(report["outcome"], "desplegado")
            self.assertEqual(report["approver"], "admin")
            self.assertEqual({r["from_revision"] for r in report["releases"]}, {7})
            self.assertEqual({r["to_revision"] for r in report["releases"]}, {8})

    def test_missing_release_is_refused_before_any_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(missing={"empresa-b-production"})
            with self.assertRaises(production.ReleaseError) as ctx:
                quiet(production.deploy, args(tmp), runner)
            self.assertIn("make tenant-create", str(ctx.exception))
            self.assertNotIn("upgrade", [v for v, _ in runner.calls])

    def test_release_not_deployed_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(status={"empresa-a-production": "pending-upgrade"})
            with self.assertRaises(production.ReleaseError):
                quiet(production.deploy, args(tmp), runner)
            self.assertNotIn("upgrade", [v for v, _ in runner.calls])
            self.assertEqual(json.loads(Path(args(tmp).report).read_text(encoding="utf-8"))["outcome"], "rechazado")

    def test_smoke_failure_rolls_back_everything_in_reverse(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(fail=[("smoke", "empresa-b-production")])
            code, report = self.run_deploy(runner, tmp)
            self.assertEqual(code, production.ROLLED_BACK)
            rollbacks = [ns for v, ns in runner.calls if v == "rollback"]
            self.assertEqual(rollbacks, ["empresa-b-production", "empresa-a-production", "frontend"])
            self.assertEqual(report["outcome"], "revertido")
            self.assertTrue(all("revisión 7" in r["result"] for r in report["releases"]))

    def test_upgrade_failure_rolls_back_only_what_was_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(fail=[("upgrade", "empresa-a-production")])
            code, _ = self.run_deploy(runner, tmp)
            self.assertEqual(code, production.ROLLED_BACK)
            self.assertNotIn(("upgrade", "empresa-b-production"), runner.calls)
            rollbacks = [ns for v, ns in runner.calls if v == "rollback"]
            self.assertEqual(rollbacks, ["empresa-a-production", "frontend"])

    def test_public_url_failure_rolls_back(self):
        def broken(url):
            raise production.CheckError(f"{url} no responde")

        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner()
            code, report = self.run_deploy(runner, tmp, check_url=["https://help-chair.example.test"], url_check=broken)
            self.assertEqual(code, production.ROLLED_BACK)
            self.assertIn("no responde", report["error"])

    def test_failed_rollback_is_reported_as_manual_emergency(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeRunner(fail=[("smoke", "empresa-a-production"), ("rollback", "frontend")])
            code, report = self.run_deploy(runner, tmp)
            self.assertEqual(code, production.ROLLBACK_FAILED)
            self.assertEqual(report["outcome"], "rollback fallido")
            front = next(r for r in report["releases"] if r["release"] == "frontend")
            self.assertEqual(front["result"], "ROLLBACK FALLIDO")


class FakeRegistry:
    def __init__(self, digests):
        self.digests = digests  # {(imagen, etiqueta): digest}

    def digest(self, image, tag):
        return self.digests.get((image, tag))


def published(version="v1.2.0", sha=SHA, skip=()):
    out = {}
    for image in production.IMAGES:
        if image in skip:
            continue
        out[(image, sha)] = out[(image, version)] = f"sha256:{image}"
    return out


class Images(unittest.TestCase):
    def test_complete_and_matching(self):
        self.assertEqual(production.image_problems(FakeRegistry(published()), "v1.2.0", SHA), [])

    def test_missing_version_tag_and_digest_mismatch(self):
        digests = published()
        del digests[("frontend", "v1.2.0")]
        digests[("events", "v1.2.0")] = "sha256:otro"
        problems = production.image_problems(FakeRegistry(digests), "v1.2.0", SHA)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("hc-frontend: falta la etiqueta v1.2.0" in p for p in problems))
        self.assertTrue(any("hc-events" in p and "digests distintos" in p for p in problems))

    def test_waits_until_published(self):
        registry = FakeRegistry(published(skip=("knowledge",)))
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds
            registry.digests = published()

        a = argparse.Namespace(version="v1.2.0", image_tag=SHA, wait=120, interval=30)
        code, _ = quiet(production.images, a, registry=registry, sleep=sleep, clock=lambda: now[0])
        self.assertEqual(code, production.OK)

    def test_gives_up_after_wait(self):
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds

        a = argparse.Namespace(version="v1.2.0", image_tag=OTHER, wait=60, interval=30)
        code, out = quiet(
            production.images, a, registry=FakeRegistry(published()), sleep=sleep, clock=lambda: now[0]
        )
        self.assertEqual(code, production.INVALID)
        self.assertIn("Imágenes incompletas", out)


if __name__ == "__main__":
    unittest.main()
