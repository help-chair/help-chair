"""Pruebas de renderizado, retención, almacenamiento externo y alertas de respaldos."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

import yaml

CHART = Path(__file__).resolve().parents[1] / "stack"
EXPECTED_DBS = ("access", "events", "incidents", "knowledge", "problems", "requests")


class DatabaseBackupsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helm = os.environ.get("HC94_HELM") or shutil.which("helm")
        if not cls.helm:
            raise RuntimeError("Helm es obligatorio")

    def render(self, *overrides, profile="testing"):
        result = subprocess.run(
            [
                self.helm,
                "template",
                "hc-backup-test",
                str(CHART),
                "-n",
                "empresa-demo",
                "-f",
                str(CHART / f"values-{profile}.yaml"),
                "--set",
                "global.imageTag=" + "0" * 40,
                "--set",
                "secrets.create=false",
                *overrides,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return [d for d in yaml.safe_load_all(result.stdout) if d]

    def test_renders_cronjob_and_pvc_per_service_db_with_7_to_14_day_retention(self):
        docs = self.render("--set", "backups.enabled=true")
        cronjobs = {
            d["metadata"]["name"]: d
            for d in docs
            if d["kind"] == "CronJob" and d["metadata"]["name"].endswith("-db-backup")
        }
        pvcs = {
            d["metadata"]["name"]: d
            for d in docs
            if d["kind"] == "PersistentVolumeClaim"
            and d["metadata"]["name"].endswith("-db-backups")
        }

        self.assertEqual(
            sorted(cronjobs.keys()), [f"{s}-db-backup" for s in EXPECTED_DBS]
        )
        self.assertEqual(sorted(pvcs.keys()), [f"{s}-db-backups" for s in EXPECTED_DBS])

        for svc in EXPECTED_DBS:
            cj = cronjobs[f"{svc}-db-backup"]
            pod_spec = cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]
            container = pod_spec["containers"][0]
            env = {e["name"]: e for e in container["env"]}
            self.assertEqual(env["RETENTION_DAYS"]["value"], "7")
            self.assertEqual(env["PGHOST"]["value"], f"{svc}-db")
            script = "\n".join(container["command"])
            self.assertIn("pg_dump", script)
            self.assertIn("pg_restore --list", script)
            self.assertIn("sha256sum", script)
            self.assertIn("ALERTA_BACKUP_FALLIDO", script)

    def test_production_enables_14_day_retention_and_alerts(self):
        docs = self.render(
            "--set",
            "backups.alerts.prometheusRule.enabled=true",
            profile="production",
        )
        cronjobs = [
            d
            for d in docs
            if d["kind"] == "CronJob" and d["metadata"]["name"].endswith("-db-backup")
        ]
        self.assertEqual(len(cronjobs), len(EXPECTED_DBS))
        for cj in cronjobs:
            env = {
                e["name"]: e["value"]
                for e in cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["env"]
                if "value" in e
            }
            self.assertEqual(env["RETENTION_DAYS"], "14")
        rules = [d for d in docs if d["kind"] == "PrometheusRule"]
        self.assertEqual(len(rules), 1)
        alert_names = {r["alert"] for r in rules[0]["spec"]["groups"][0]["rules"]}
        self.assertEqual(alert_names, {"DatabaseBackupJobFailed", "DatabaseBackupStale"})

    def test_offsite_sync_adds_init_dump_and_s3_replication_container(self):
        docs = self.render(
            "--set",
            "backups.enabled=true",
            "--set",
            "backups.offsite.enabled=true",
            "--set",
            "backups.offsite.endpoint=https://storage.googleapis.com",
            "--set",
            "backups.offsite.bucket=hc-prod-backups",
        )
        cj = next(
            d
            for d in docs
            if d["kind"] == "CronJob" and d["metadata"]["name"] == "access-db-backup"
        )
        pod_spec = cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        self.assertEqual(pod_spec["initContainers"][0]["name"], "pg-dump")
        self.assertEqual(pod_spec["containers"][0]["name"], "offsite-sync")
        sync_args = pod_spec["containers"][0]["args"]
        self.assertEqual(sync_args[0], "copy")
        self.assertIn("--checksum", sync_args)

    def test_retention_policy_deletes_dumps_older_than_retention_window(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            old_dump = base / "events-20261120T030000Z.dump"
            recent_dump = base / "events-20261203T030000Z.dump"
            old_dump.write_bytes(b"old")
            recent_dump.write_bytes(b"recent")

            now = time.time()
            os.utime(old_dump, (now - 8 * 86400, now - 8 * 86400))
            os.utime(recent_dump, (now - 2 * 86400, now - 2 * 86400))

            subprocess.run(
                [
                    "sh",
                    "-ec",
                    'keep_days=$((7 - 1)); find "$1" -maxdepth 1 -type f -name "events-*.dump" -mtime "+${keep_days}" -delete',
                    "_",
                    tmpdir,
                ],
                check=True,
            )

            self.assertFalse(old_dump.exists())
            self.assertTrue(recent_dump.exists())


if __name__ == "__main__":
    unittest.main()
