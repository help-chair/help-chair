"""Suspensión y reactivación: orden, idempotencia y seguridad, sin clúster."""

import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "suspend", Path(__file__).parents[1] / "tenant_suspend.py"
)
suspend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(suspend)


def obj(kind, name, replicas=None, saved=None, cron_suspended=None):
    item = {"kind": kind, "metadata": {"name": name}, "spec": {}}
    if replicas is not None:
        item["spec"]["replicas"] = replicas
    if cron_suspended is not None:
        item["spec"]["suspend"] = cron_suspended
    if saved is not None:
        item["metadata"]["annotations"] = {suspend.SAVED: saved}
    return item


def running():
    return {
        "Deployment": [obj("Deployment", "events", 2), obj("Deployment", "access", 1)],
        "StatefulSet": [obj("StatefulSet", "events-db", 1), obj("StatefulSet", "broker", 1)],
        "CronJob": [obj("CronJob", "problems-patterns", cron_suspended=False)],
    }


def suspended():
    return {
        "Deployment": [
            obj("Deployment", "events", 0, saved="2"),
            obj("Deployment", "access", 0, saved="1"),
            obj("Deployment", "idle", 0),
        ],
        "StatefulSet": [obj("StatefulSet", "events-db", 0, saved="1")],
        "CronJob": [obj("CronJob", "problems-patterns", cron_suspended=True, saved="running")],
    }


def args(**extra):
    base = dict(
        action="suspend", empresa="empresa-a", environment="testing", namespace=None,
        context="isolated", confirm=True, dry_run=False,
    )
    base.update(extra)
    return argparse.Namespace(**base)


class Plans(unittest.TestCase):
    def test_suspend_apps_before_databases_and_records_replicas(self):
        steps = suspend.plan_suspend(running())
        scales = [s[1] for s in steps if s[0] == "scale"]
        self.assertEqual(scales, ["deployment/events", "deployment/access",
                                  "statefulset/events-db", "statefulset/broker"])
        self.assertIn(["annotate", "deployment/events", f"{suspend.SAVED}=2", "--overwrite"], steps)
        self.assertIn(["patch", "cronjob/problems-patterns", "-p", '{"spec":{"suspend":true}}'], steps)
        for step in steps:  # nunca se borra nada
            self.assertNotIn("delete", step)

    def test_suspend_twice_does_nothing(self):
        self.assertEqual(suspend.plan_suspend(suspended()), [])

    def test_resume_databases_first_and_waits_before_apps(self):
        steps = suspend.plan_resume(suspended())
        names = [s[1] if s[0] == "scale" else None for s in steps]
        scales = [n for n in names if n]
        self.assertEqual(scales[0], "statefulset/events-db")
        first_app = steps.index(["scale", "deployment/events", "--replicas=2"])
        wait_db = steps.index(["rollout", "status", "statefulset/events-db", "--timeout=300s"])
        self.assertLess(wait_db, first_app)

    def test_resume_restores_saved_replicas_and_skips_untouched(self):
        steps = suspend.plan_resume(suspended())
        self.assertIn(["scale", "deployment/events", "--replicas=2"], steps)
        self.assertIn(["scale", "deployment/access", "--replicas=1"], steps)
        self.assertFalse([s for s in steps if "deployment/idle" in s])
        self.assertIn(["patch", "cronjob/problems-patterns", "-p", '{"spec":{"suspend":false}}'], steps)

    def test_resume_on_running_stack_does_nothing(self):
        self.assertEqual(suspend.plan_resume(running()), [])

    def test_cronjob_already_suspended_by_chart_is_left_alone(self):
        groups = running()
        groups["CronJob"] = [obj("CronJob", "kept", cron_suspended=True)]
        steps = suspend.plan_suspend(groups)
        self.assertFalse([s for s in steps if "cronjob/kept" in s])


class Safety(unittest.TestCase):
    def test_requires_explicit_context(self):
        with self.assertRaises(ValueError):
            suspend.namespace_of(args(context=None))

    def test_requires_valid_environment(self):
        with self.assertRaises(ValueError):
            suspend.namespace_of(args(environment="staging"))

    def test_namespace_is_company_dash_environment(self):
        self.assertEqual(suspend.namespace_of(args()), "empresa-a-testing")
        self.assertEqual(suspend.namespace_of(args(namespace="empresa-demo")), "empresa-demo")

    def test_rejects_unsafe_namespace(self):
        for bad in ("Empresa A", "ns;rm", "-x", "a" * 64):
            with self.assertRaises(ValueError):
                suspend.namespace_of(args(namespace=bad))

    def test_refuses_namespace_without_chart_objects(self):
        with patch.object(suspend, "command", return_value=json.dumps({"items": []})):
            with self.assertRaises(ValueError):
                suspend.read_workloads(["kubectl"])

    def test_without_confirmation_only_prints_and_fails(self):
        calls = []

        def fake(argv):
            calls.append(argv)
            if "get" in argv and "deployment,statefulset,cronjob" in argv:
                items = [i for g in running().values() for i in g]
                return json.dumps({"items": items})
            return ""

        out = io.StringIO()
        with patch.object(suspend, "command", fake), contextlib.redirect_stdout(out):
            with self.assertRaises(ValueError):
                suspend.execute(args(confirm=False))
        self.assertFalse([c for c in calls if "scale" in c or "patch" in c])
        self.assertIn("scale", out.getvalue())

    def test_dry_run_never_changes_the_cluster(self):
        calls = []

        def fake(argv):
            calls.append(argv)
            if "get" in argv and "deployment,statefulset,cronjob" in argv:
                return json.dumps({"items": [i for g in running().values() for i in g]})
            return ""

        with patch.object(suspend, "command", fake), contextlib.redirect_stdout(io.StringIO()):
            suspend.execute(args(dry_run=True, confirm=True))
        self.assertFalse([c for c in calls if "scale" in c or "patch" in c or "annotate" in c])


if __name__ == "__main__":
    unittest.main()
