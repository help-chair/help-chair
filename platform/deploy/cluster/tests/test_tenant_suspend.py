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


HOST = "empresa-a.help-chair.com"
APP_RULES = [{
    "host": HOST,
    "http": {"paths": [
        {"path": "/api/events", "pathType": "Prefix",
         "backend": {"service": {"name": "events", "port": {"number": 8001}}}},
        {"path": "/", "pathType": "Prefix",
         "backend": {"service": {"name": "frontend", "port": {"number": 8080}}}},
    ]},
}]


def ingress(rules=None, saved_rules=None):
    item = {"kind": "Ingress", "metadata": {"name": "empresa-a"},
            "spec": {"rules": rules if rules is not None else APP_RULES}}
    if saved_rules is not None:
        item["metadata"]["annotations"] = {suspend.RULES_SAVED: json.dumps(saved_rules)}
    return item


def with_page(groups, replicas):
    groups["page"] = obj("Deployment", suspend.PAGE, replicas)
    return groups


def kubectl(calls, groups, ingresses=(), state="activa"):
    """Simula kubectl get de cargas, ingress y configmap; registra cada llamada."""

    def fake(argv):
        calls.append(argv)
        if "get" in argv and "deployment,statefulset,cronjob" in argv:
            items = [i for k, g in groups.items() if k != "page" for i in g]
            if groups.get("page"):
                items.append(groups["page"])
            return json.dumps({"items": items})
        if "get" in argv and "ingress" in argv:
            return json.dumps({"items": list(ingresses)})
        if "get" in argv and "configmap" in argv:
            items = [] if state is None else [
                {"metadata": {"name": suspend.STATE}, "data": {"estado": state}}]
            return json.dumps({"items": items})
        return ""

    return fake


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


class BrokerOrder(unittest.TestCase):
    """Observación de la prueba en hc-testing: el broker es un Deployment y va con las BD."""

    def groups(self, broker_saved=None):
        broker = obj("Deployment", "broker", 0 if broker_saved else 1, saved=broker_saved)
        broker["metadata"]["labels"] = {suspend.COMPONENT: "broker"}
        return {
            "Deployment": [broker, obj("Deployment", "events", 0 if broker_saved else 1,
                                       saved="1" if broker_saved else None)],
            "StatefulSet": [obj("StatefulSet", "events-db", 0 if broker_saved else 1,
                                saved="1" if broker_saved else None)],
            "CronJob": [],
        }

    def test_suspend_stops_broker_after_apps(self):
        scales = [s[1] for s in suspend.plan_suspend(self.groups()) if s[0] == "scale"]
        self.assertEqual(scales, ["deployment/events", "deployment/broker", "statefulset/events-db"])

    def test_resume_starts_broker_and_waits_before_apps(self):
        steps = suspend.plan_resume(self.groups(broker_saved="1"))
        broker_ready = steps.index(["rollout", "status", "deployment/broker", "--timeout=300s"])
        first_app = steps.index(["scale", "deployment/events", "--replicas=1"])
        self.assertLess(broker_ready, first_app)


class PageAndState(unittest.TestCase):
    """Página de empresa suspendida y registro del estado (criterio pendiente de #352)."""

    def test_suspend_shows_page_before_stopping_apps(self):
        steps = suspend.plan_suspend(with_page(running(), 0), [ingress()], "activa")
        page_on = steps.index(["scale", "deployment/suspendida", "--replicas=1"])
        ready = steps.index(["rollout", "status", "deployment/suspendida", "--timeout=120s"])
        switch = next(i for i, s in enumerate(steps) if s[:2] == ["patch", "ingress/empresa-a"])
        first_app = steps.index(["scale", "deployment/events", "--replicas=0"])
        self.assertLess(page_on, ready)
        self.assertLess(ready, switch)
        self.assertLess(switch, first_app)
        # la página no se apaga ni se anota como una app más
        self.assertNotIn(["scale", "deployment/suspendida", "--replicas=0"], steps)

    def test_suspend_saves_rules_and_sends_every_path_to_page(self):
        steps = suspend.plan_suspend(with_page(running(), 0), [ingress()], "activa")
        saved = next(s for s in steps if s[:2] == ["annotate", "ingress/empresa-a"])
        self.assertEqual(json.loads(saved[2].split("=", 1)[1]), APP_RULES)
        patch_step = next(s for s in steps if s[:2] == ["patch", "ingress/empresa-a"])
        rules = json.loads(patch_step[-1])[0]["value"]
        self.assertEqual(rules[0]["host"], HOST)
        self.assertEqual(rules[0]["http"]["paths"], [{
            "path": "/", "pathType": "Prefix",
            "backend": {"service": {"name": "suspendida", "port": {"number": 8080}}},
        }])

    def test_suspend_records_state_last(self):
        steps = suspend.plan_suspend(with_page(running(), 0), [ingress()], "activa")
        self.assertEqual(steps[-1], ["label", "configmap/estado-empresa",
                                     "help-chair.io/estado=suspendida", "--overwrite"])
        data = json.loads(steps[-2][-1])["data"]
        self.assertEqual(data["estado"], "suspendida")
        self.assertRegex(data["desde"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_suspend_twice_with_page_does_nothing(self):
        page_rules = suspend.page_rules(APP_RULES)
        groups = with_page(suspended(), 1)
        self.assertEqual(
            suspend.plan_suspend(groups, [ingress(page_rules, APP_RULES)], "suspendida"), [])

    def test_resume_restores_ingress_after_apps_are_ready_then_state(self):
        page_rules = suspend.page_rules(APP_RULES)
        steps = suspend.plan_resume(
            with_page(suspended(), 1), [ingress(page_rules, APP_RULES)], "suspendida")
        restore = next(s for s in steps if s[:2] == ["patch", "ingress/empresa-a"])
        self.assertEqual(json.loads(restore[-1])[0]["value"], APP_RULES)
        app_ready = steps.index(["rollout", "status", "deployment/events", "--timeout=300s"])
        self.assertLess(app_ready, steps.index(restore))
        self.assertLess(steps.index(restore),
                        steps.index(["scale", "deployment/suspendida", "--replicas=0"]))
        self.assertIn(["annotate", "ingress/empresa-a", suspend.RULES_SAVED + "-"], steps)
        self.assertEqual(steps[-1], ["label", "configmap/estado-empresa",
                                     "help-chair.io/estado=activa", "--overwrite"])

    def test_resume_on_active_stack_with_page_does_nothing(self):
        self.assertEqual(suspend.plan_resume(with_page(running(), 0), [ingress()], "activa"), [])

    def test_helm_upgrade_while_suspended_leaves_stale_note_that_is_ignored(self):
        # helm upgrade devolvió las reglas pero dejó la anotación: suspender de nuevo la reescribe
        steps = suspend.plan_suspend(with_page(running(), 0), [ingress(None, APP_RULES)], "activa")
        self.assertTrue([s for s in steps if s[:2] == ["patch", "ingress/empresa-a"]])

    def test_old_chart_without_page_or_state_only_scales(self):
        steps = suspend.plan_suspend(running(), [ingress()], None)
        self.assertFalse([s for s in steps if "ingress/empresa-a" in s])
        self.assertFalse([s for s in steps if "configmap/estado-empresa" in s])
        self.assertIn(["scale", "deployment/events", "--replicas=0"], steps)

    def test_status_only_reads(self):
        calls = []
        out = io.StringIO()
        fake = kubectl(calls, with_page(suspended(), 1), [ingress()], "suspendida")
        with patch.object(suspend, "command", fake), contextlib.redirect_stdout(out):
            suspend.execute(args(action="status", confirm=False))
        self.assertIn("empresa-a-testing: suspendida", out.getvalue())
        self.assertFalse([c for c in calls if {"scale", "patch", "annotate", "label"} & set(c)])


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

        fake = kubectl(calls, running())

        out = io.StringIO()
        with patch.object(suspend, "command", fake), contextlib.redirect_stdout(out):
            with self.assertRaises(ValueError):
                suspend.execute(args(confirm=False))
        self.assertFalse([c for c in calls if "scale" in c or "patch" in c])
        # cada línea se puede copiar a una shell: lleva el contexto y el JSON entre comillas
        line = next(x for x in out.getvalue().splitlines() if "cronjob/problems-patterns" in x
                    and "patch" in x)
        self.assertEqual(line, "kubectl --context isolated -n empresa-a-testing patch "
                               "cronjob/problems-patterns -p '{\"spec\":{\"suspend\":true}}'")

    def test_dry_run_never_changes_the_cluster(self):
        calls = []

        fake = kubectl(calls, running())

        with patch.object(suspend, "command", fake), contextlib.redirect_stdout(io.StringIO()):
            suspend.execute(args(dry_run=True, confirm=True))
        self.assertFalse([c for c in calls if "scale" in c or "patch" in c or "annotate" in c])


if __name__ == "__main__":
    unittest.main()
