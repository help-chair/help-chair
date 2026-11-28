"""Matriz offline extraída de #88; no ejecuta Git, shell, builds o publicación."""

import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import revisions


class Revisions(unittest.TestCase):
    def test_profiles_are_existing_component_paths(self):
        self.assertEqual(
            revisions.PROFILES,
            {
                name: f"services/{name}"
                for name in (
                    "events",
                    "access",
                    "requests",
                    "incidents",
                    "problems",
                    "knowledge",
                )
            }
            | {"frontend": "frontend"},
        )

    def test_release_matrix(self):
        for name in revisions.PROFILES:
            for branch in ("develop", "main", "feature/x"):
                for tag in (
                    "",
                    f"{name}/v1.2.3",
                    "other/v1.2.3",
                    f"{name}/v01.2.3",
                    f"{name}/v1.2.3+meta",
                    f"{name}/v1.2.3-rc.1",
                    "latest",
                ):
                    for change in ("", "88"):
                        with self.subTest(
                            name=name, branch=branch, tag=tag, change=change
                        ):
                            expected = (
                                []
                                if change
                                else (
                                    ["1.2.3"]
                                    if tag == f"{name}/v1.2.3"
                                    else (
                                        [None]
                                        if not tag and branch == "develop"
                                        else []
                                    )
                                )
                            )
                            self.assertEqual(
                                revisions.release(name, branch, tag, change), expected
                            )

    def test_sha_validation_and_environment_mismatch(self):
        for actual, expected in (("invalid", ""), ("A" * 40, ""), ("a" * 40, "b" * 40)):
            with (
                patch.dict(os.environ, {"GIT_COMMIT": expected}, clear=True),
                patch.object(revisions, "git", return_value=actual),
                self.assertRaises(RuntimeError),
            ):
                revisions.identity("knowledge")

    def test_tag_target_and_origin_main_required(self):
        for target, ancestor in (("b" * 40, True), ("a" * 40, False)):
            with (
                patch.dict(os.environ, {"TAG_NAME": "knowledge/v1.2.3"}, clear=True),
                patch.object(revisions, "git", side_effect=["a" * 40, target]),
                patch.object(
                    revisions.subprocess,
                    "run",
                    side_effect=None
                    if ancestor
                    else subprocess.CalledProcessError(1, "git"),
                ),
                self.assertRaises((RuntimeError, subprocess.CalledProcessError)),
            ):
                revisions.identity("knowledge")

    def test_annotated_tag_resolves_to_commit_and_checks_ancestry(self):
        with (
            patch.dict(os.environ, {"TAG_NAME": "knowledge/v1.2.3"}, clear=True),
            patch.object(revisions, "git", return_value="a" * 40) as reader,
            patch.object(revisions.subprocess, "run") as command,
        ):
            self.assertEqual(revisions.identity("knowledge"), ("a" * 40, ["1.2.3"]))
        self.assertEqual(
            reader.call_args.args, ("rev-parse", "refs/tags/knowledge/v1.2.3^{commit}")
        )
        command.assert_called_once_with(
            [
                "git",
                "merge-base",
                "--is-ancestor",
                "a" * 40,
                "refs/remotes/origin/main",
            ],
            cwd=revisions.ROOT,
            check=True,
            capture_output=True,
        )

    def test_develop_and_fork_pr(self):
        for change, expected in (("", [None]), ("301", [])):
            with (
                patch.dict(
                    os.environ,
                    {
                        "BRANCH_NAME": "develop",
                        "CHANGE_ID": change,
                        "CHANGE_FORK": "untrusted-fork",
                    },
                    clear=True,
                ),
                patch.object(revisions, "git", return_value="a" * 40),
                patch.object(revisions.subprocess, "run") as command,
            ):
                self.assertEqual(revisions.identity("problems"), ("a" * 40, expected))
                command.assert_not_called()
        self.assertEqual(
            revisions.release("problems", "develop", "problems/v1.2.3", "301"), []
        )

    def test_malicious_refs_never_become_commands_or_create_sentinel(self):
        with tempfile.TemporaryDirectory() as private:
            sentinel = Path(private) / "sentinel"
            for tag in (
                "--help",
                "knowledge/v1.2.3;touch " + str(sentinel),
                "$(touch " + str(sentinel) + ")",
                "../main",
                "main^{commit}",
            ):
                with (
                    patch.dict(os.environ, {"TAG_NAME": tag}, clear=True),
                    patch.object(revisions, "git", return_value="a" * 40) as reader,
                    patch.object(revisions.subprocess, "run") as command,
                ):
                    self.assertEqual(revisions.identity("knowledge"), ("a" * 40, []))
                    reader.assert_called_once_with("rev-parse", "HEAD")
                    command.assert_not_called()
                    self.assertFalse(sentinel.exists())
        with patch.object(revisions, "git") as reader, self.assertRaises(ValueError):
            revisions.identity("knowledge;touch sentinel")
        reader.assert_not_called()

    def test_git_uses_argument_list_and_private_error_output(self):
        with patch.object(
            revisions.subprocess, "check_output", return_value="a\n"
        ) as reader:
            self.assertEqual(revisions.git("rev-parse", "HEAD"), "a")
        reader.assert_called_once_with(
            ["git", "rev-parse", "HEAD"],
            cwd=revisions.ROOT,
            text=True,
            stderr=subprocess.PIPE,
        )

    def test_cli_decision_and_sanitized_error(self):
        for versions, output in (([], "false\n"), ([None], "true\n")):
            with (
                patch("sys.argv", ["revisions.py", "knowledge"]),
                patch.object(revisions, "identity", return_value=("a" * 40, versions)),
                contextlib.redirect_stdout(io.StringIO()) as stream,
            ):
                revisions.main()
            self.assertEqual(stream.getvalue(), output)
        with (
            patch("sys.argv", ["revisions.py", "knowledge"]),
            patch.object(revisions, "identity", side_effect=OSError("private-marker")),
            self.assertRaises(SystemExit) as error,
        ):
            revisions.main()
        self.assertNotIn("private-marker", str(error.exception))


if __name__ == "__main__":
    unittest.main()
