"""Render canónico: evita que la cuota legada bloquee el stack o su rollout."""

from pathlib import Path
import unittest

import budget
import yaml


class QuotaProfiles(unittest.TestCase):
    def test_legacy_defaults_match_chart_and_both_profiles_fit_rollout(self):
        legacy = list(
            yaml.safe_load_all(
                (Path(__file__).parents[1] / "k8s/testing-resources.yaml").read_text()
            )
        )
        for environment in ("testing", "production"):
            with self.subTest(environment=environment):
                docs = budget.render("helm", environment)
                demand = budget.totals(budget.inventory(docs), True) | budget.storage(
                    docs
                )
                checks = budget.quota_checks(docs, demand)
                self.assertTrue(checks)
                self.assertTrue(all(c["fits"] for c in checks))
                if environment == "testing":
                    for kind in ("LimitRange", "ResourceQuota"):
                        self.assertEqual(
                            next(d["spec"] for d in legacy if d["kind"] == kind),
                            next(d["spec"] for d in docs if d and d["kind"] == kind),
                        )


if __name__ == "__main__":
    unittest.main()
