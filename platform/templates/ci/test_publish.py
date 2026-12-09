"""Publicación: fases permitidas, credenciales aisladas y auth efímera."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish


class Publication(unittest.TestCase):
    def test_denied_revision_never_invokes_engine(self):
        with (
            patch.object(publish, "identity", return_value=("a" * 40, [])),
            patch.object(publish, "execute") as execute,
        ):
            with self.assertRaises(ValueError):
                publish.publish("events", "push")
            execute.assert_not_called()

    def test_all_components_build_without_credentials(self):
        for component in publish.PROFILES:
            with (
                self.subTest(component=component),
                tempfile.TemporaryDirectory() as private,
            ):
                (Path(private) / publish.PROFILES[component]).mkdir(parents=True)
                with (
                    patch.object(publish, "ROOT", Path(private)),
                    patch.object(publish, "identity", return_value=("a" * 40, [None])),
                    patch.object(publish, "engine", return_value="podman"),
                    patch.object(publish, "execute") as execute,
                ):
                    publish.publish(component, "build")
                    args = execute.call_args.args[0]
                    self.assertEqual(
                        args[1], "image" if component == "frontend" else "build"
                    )
                    self.assertIn("TAG=" + "a" * 40, args)

    def test_push_uses_stdin_private_auth_and_semver(self):
        for engine in ("podman", "docker"):
            with (
                self.subTest(engine=engine),
                patch.object(publish, "identity", return_value=("a" * 40, ["1.2.3"])),
                patch.object(publish, "engine", return_value=engine),
                patch.dict(
                    os.environ, {"GHCR_USER": "synthetic", "GHCR_TOKEN": "test-only"}
                ),
                patch.object(publish, "execute") as execute,
            ):
                publish.publish("events", "push")
                calls = execute.call_args_list
                self.assertEqual(len(calls), 4)
                self.assertEqual(calls[0].kwargs["data"], b"test-only\n")
                for call in calls:
                    self.assertNotIn("test-only", " ".join(call.args[0]))
                    self.assertNotIn("GHCR_TOKEN", call.kwargs["env"])
                login = calls[0].args[0]
                authpath = (
                    login[login.index("--authfile") + 1]
                    if engine == "podman"
                    else login[2]
                )
                self.assertFalse(Path(authpath).exists())
                self.assertTrue(calls[-1].args[0][-1].endswith(":1.2.3"))

    def test_missing_credentials_never_logs_in(self):
        with (
            patch.object(publish, "identity", return_value=("a" * 40, [None])),
            patch.object(publish, "engine", return_value="podman"),
            patch.dict(os.environ, {}, clear=True),
            patch.object(publish, "execute") as execute,
        ):
            with self.assertRaises(ValueError):
                publish.publish("events", "push")
            execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
