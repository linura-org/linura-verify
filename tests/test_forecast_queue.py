"""Public FIFO forecast input binding and ordering."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import forecast_queue as queue  # noqa: E402


class Forecast(unittest.TestCase):
    def test_pins_every_head_with_preflight(self):
        rows = [[1, "repo", "a", "a" * 40, "main"], [3, "repo", "nested/b", "b" * 40, "main"]]
        with patch.object(queue.prediction, "predict", return_value={"status": "predicted"}) as predict:
            result = queue.forecast("0" * 40, "repo", rows)
            self.assertIs(result, predict.return_value)
            predict.assert_called_once_with(Path.cwd(), ("refs/remotes/origin/main", "0" * 40),
                                            [("1", "refs/remotes/origin/a", "a" * 40),
                                             ("3", "refs/remotes/origin/nested/b", "b" * 40)], check=True)

    def test_only_known_queue_blockers_are_diagnostics(self):
        rows = [[1, "repo", "a", "a" * 40, "main"]]
        with patch.object(queue.prediction, "predict") as predict:
            for reason in ("conflict", "empty_squash", "reversed_dependency"):
                predict.return_value = dict(status="blocked", failure=dict(reason=reason))
                self.assertIs(queue.forecast("0" * 40, "repo", rows), predict.return_value)
            for reason in ("stale_or_missing_ref", "git_failed", "git_unavailable_or_timeout",
                           "unsupported_repository", "unsupported_git_data_or_storage", "not_a_commit",
                           "whitespace_or_conflict_marker", "duplicate_decision", "python_syntax",
                           "unsupported_python_input", "unknown"):
                predict.return_value = dict(status="blocked", failure=dict(reason=reason))
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "prediction"):
                    queue.forecast("0" * 40, "repo", rows)

    def test_never_skip_an_unsupported_predecessor(self):
        valid = [2, "repo", "a", "a" * 40, "main"]
        with patch.object(queue.prediction, "predict") as predict:
            for first in ([1, "fork", "z", "", "main"], [1, "repo", "z", "", "other"],
                          [3, "repo", "z", "", "main"], valid):
                report = queue.forecast("0" * 40, "repo", [first, valid])
                self.assertEqual(report["status"], "blocked")
                self.assertTrue(report["advisory_only"])
            self.assertEqual(queue.forecast("0" * 40, "repo", [])["status"], "empty")
            predict.assert_not_called()
