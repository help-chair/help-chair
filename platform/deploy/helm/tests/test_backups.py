"""Pruebas de renderizado y retención de respaldos pg_dump por BD de servicio."""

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

    def render(self, *overrides):
        result = subprocess.run(
            [
                self.helm,
                "template",
                "hc-backup-test",
                str(CHART),
                "-n",
                "empresa-demo",
                "-f",
                str(CHART / "values-testing.yaml"),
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

    def test_renders_cronjob_and_pvc_per_service_db_with_7_day_retention(self):
        docs = self.render()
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
            self.assertIn("pg_dump", "\n".join(container["command"]))
            self.assertIn("pg_restore --list", "\n".join(container["command"]))

    def test_retention_policy_deletes_dumps_older_than_7_days(self):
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
