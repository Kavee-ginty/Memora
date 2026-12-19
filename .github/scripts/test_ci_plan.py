import subprocess
import unittest
from unittest.mock import patch

from ci_plan import BACKEND, FULL, select_jobs


class CheckSelection(unittest.TestCase):
    @patch("ci_plan.subprocess.check_output")
    def test_paths(self, diff):
        for paths, expected in [
            (["docs/task.md", "README.md"], set()),
            (["backend/src/api.py"], BACKEND),
            (["content/physics/pilot/questions/q.json"], BACKEND),
            (["mobile/lib/main.dart"], {"flutter"}),
            (["mobile/android/build.gradle"], {"flutter", "flutter-build"}),
            (["mobile/pubspec.lock"], {"flutter", "flutter-build"}),
            (
                ["docs/a\nb.md", "mobile/test/a.dart", "backend/b.py"],
                BACKEND | {"flutter"},
            ),
            (["contracts/dart/client.dart"], FULL),
            ([".github/workflows/ci.yml"], FULL),
            (["new-root/file"], FULL),
        ]:
            with self.subTest(paths=paths):
                diff.return_value = b"".join(path.encode() + b"\0" for path in paths)
                self.assertEqual(
                    select_jobs("pull_request", "refs/pull/1/merge", "abc"), expected
                )

    @patch("ci_plan.subprocess.check_output")
    def test_push_and_fallbacks(self, diff):
        develop = "refs/heads/develop"
        diff.return_value = b"mobile/lib/main.dart\0"
        self.assertEqual(
            select_jobs("push", develop, "abc"), {"flutter", "flutter-build"}
        )
        diff.return_value = b"docs/readme.md\0"
        self.assertEqual(select_jobs("push", develop, "abc"), set())
        self.assertEqual(select_jobs("push", "refs/heads/main", "abc"), FULL)
        self.assertEqual(select_jobs("workflow_dispatch", develop, ""), FULL)
        self.assertEqual(select_jobs("push", develop, "0" * 40), FULL)
        diff.side_effect = subprocess.CalledProcessError(128, "git")
        self.assertEqual(select_jobs("push", develop, "abc"), FULL)
