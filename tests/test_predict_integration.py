"""Offline advisory predictions compared to real squash operations in local fixtures."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import predict_integration as prediction  # noqa: E402


@unittest.skipUnless(sys.platform == "linux" and shutil.which("git", path=os.defpath),
                     "the optional offline predictor requires Linux Git")
class Predictions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        help_text = subprocess.run(["git", "merge-tree", "-h"], env=prediction.ENV,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
        if b"--write-tree" not in help_text.stdout:
            raise unittest.SkipTest("Git merge-tree --write-tree unavailable")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args], env=prediction.ENV,
                                       stderr=subprocess.PIPE, timeout=10).decode().strip()

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.git("init", "--template=", "-q", "-b", "main")
        self.base = ("refs/heads/main", self.commit({"shared": "a\nb\nc\nd\ne\n", "ok.py": "x = 0\n"}))

    def commit(self, files):
        for name, contents in files.items():
            path = self.repo / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(contents, encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture", "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def branch(self, number, files, parent="main"):
        name = "candidate-" + str(number)
        self.git("checkout", "-qb", name, parent)
        return str(number), "refs/heads/" + name, self.commit(files)

    def predict(self, *entries, **options):
        return prediction.predict(self.repo, self.base, entries, **options)

    def blocked(self, result, reason):
        self.assertEqual(result["status"], "blocked", result)
        self.assertEqual(result["failure"]["reason"], reason)
        self.assertNotIn("prediction", result)
        self.assertIs(result["advisory_only"], True)

    def test_driver_and_tool_drift_clears_the_prediction(self):
        left = self.branch(1, {"independent": "landed"})
        original = self.predict(left)
        changed = prediction.identity(dict(runtime=prediction.runtime(), extra="change"))
        with patch.object(prediction, "runtime", return_value=changed):
            after = self.predict(left)
        self.assertEqual(original["steps"], after["steps"])
        self.assertNotEqual(original["prediction"], after["prediction"])
        with patch.object(prediction, "runtime", side_effect=[original["runtime"], changed]):
            failure = self.predict(left)
        self.blocked(failure, "changed_prediction_runtime")
        self.assertEqual(failure["steps"], [])

    def test_overlap_matches_real_squashes_and_reordered_queue_has_own_identity(self):
        left = self.branch(1, {"shared": "left\nb\nc\nd\ne\n"})
        right = self.branch(2, {"shared": "a\nb\nc\nd\nright\n"})
        result = self.predict(left, right, check=True)
        self.assertEqual(result["status"], "predicted", result)
        self.assertEqual(result, self.predict(left, right, check=True))
        self.assertEqual(result["steps"][1]["overlap"], ["shared"])
        reverse = self.predict(right, left, check=True)
        self.assertEqual(result["steps"][-1]["tree"], reverse["steps"][-1]["tree"])
        self.assertNotEqual(result["prediction"], reverse["prediction"])
        self.git("checkout", "-q", "main")
        for entry, step in zip((left, right), result["steps"], strict=True):
            self.assertEqual(step["parent_tree"], self.git("rev-parse", "HEAD^{tree}"))
            self.git("merge", "--squash", entry[2])
            self.assertEqual(step["tree"], self.git("write-tree"))
            self.git("commit", "-qm", "real squash with a different message")
        self.blocked(self.predict(left, right), "stale_or_missing_ref")

    def test_conflict_blocks_the_tail_and_reveals_no_contents(self):
        first = self.branch(1, {"shared": "private text\n"})
        conflict = self.branch(2, {"shared": "different text\n"})
        later = self.branch(3, {"another": "new\n"})
        result = self.predict(first, conflict, later)
        self.blocked(result, "conflict")
        self.assertEqual(result["failure"]["paths"], ["shared"])
        self.assertEqual([s["number"] for s in result["steps"]], [1, 2])
        self.assertNotIn("tree", result["steps"][-1])
        self.assertNotIn("private text", json.dumps(result))

    def test_stack_uses_squash_ancestry_and_checks_declared_dependencies(self):
        first = self.branch(10, {"first": "a\n"})
        stacked = self.branch(20, {"second": "b\n"}, first[2])
        pair = [("20", "10")]
        result = self.predict(first, stacked, requires=pair)
        self.assertEqual(result["status"], "predicted", result)
        self.assertEqual(result["steps"][1]["merge_base"], self.base[1])
        self.assertEqual(result["steps"][1]["tree"], self.git("rev-parse", "HEAD^{tree}"))
        self.blocked(self.predict(stacked, first), "reversed_dependency")
        self.blocked(self.predict(stacked, first, requires=pair), "missing_or_late_dependency")
        self.blocked(self.predict(stacked, requires=pair), "missing_or_late_dependency")
        self.blocked(self.predict(first, stacked, requires=pair * 2), "duplicate_dependency")
        changed = self.branch(30, {"first": "changed\n"}, first[2])
        self.blocked(self.predict(first, changed), "conflict")

    def test_stale_head_missing_ref_and_same_tree_new_commit(self):
        original = self.branch(1, {"first": "a\n"})
        before = self.predict(original)
        replacement = self.commit({})
        self.blocked(self.predict(original), "stale_or_missing_ref")
        after = self.predict((*original[:2], replacement))
        self.assertEqual(before["steps"][0]["tree"], after["steps"][0]["tree"])
        self.assertNotEqual(before["prediction"], after["prediction"])
        self.blocked(self.predict(("2", "refs/heads/missing", replacement)), "stale_or_missing_ref")

    def test_recheck_pins_after_work(self):
        candidate = self.branch(1, {"new": "a\n"})
        integrate = prediction.integrate

        def race(*args):
            integrate(*args)
            self.commit({"new": "updated\n"})

        with patch.object(prediction, "integrate", side_effect=race):
            result = self.predict(candidate)
        self.blocked(result, "stale_or_missing_ref")
        self.assertEqual(result["steps"], [])

    def test_ambiguous_inputs_do_not_start_a_merge(self):
        first = self.branch(1, {"new": "a\n"})
        for rows, reason in (([], "queue_size"), ([first] * 101, "queue_size"),
                             ([first, first], "duplicate_candidate"),
                             ([("2", first[1], first[2][:8])], "invalid_commit"),
                             ([("2", "--all", first[2])], "invalid_ref"),
                             ([("0", first[1], first[2])], "invalid_number")):
            with self.subTest(reason=reason):
                self.blocked(self.predict(*rows), reason)
        self.blocked(self.predict(self.branch(3, {})), "empty_squash")
        self.git("checkout", "--orphan", "other")
        other = self.commit({"new": "standalone\n"})
        self.blocked(self.predict(("4", "refs/heads/other", other)), "missing_or_ambiguous_merge_base")

    def test_decision_numbers_have_one_decimal_identity(self):
        for n, (padded, plain) in enumerate((("0087", "87"), ("0000", "0"))):
            first = self.branch(2*n+1, {f"docs/decisions/{padded}-left.md": "first\n"})
            second = self.branch(2*n+2, {f"docs/decisions/{plain}-right.md": "second\n"})
            result = self.predict(first, second, check=True)
            self.blocked(result, "duplicate_decision")
            self.assertEqual(result["failure"]["number"], plain)

    def test_static_preflight_fails_without_executing_candidate_files(self):
        marker = self.repo / "executed"
        program = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
        first = self.branch(1, {"run.py": program, "docs/decisions/0001-a.md": "first\n"})
        second = self.branch(2, {"docs/decisions/0001-b.md": "second\n"})
        bad = self.branch(3, {"syntax.py": "def incomplete(\n"})
        space = self.branch(4, {"file": "extra space \n"})
        self.assertEqual(self.predict(first, second, bad, space)["status"], "predicted")
        self.blocked(self.predict(first, second, check=True), "duplicate_decision")
        self.blocked(self.predict(first, bad, check=True), "python_syntax")
        self.blocked(self.predict(first, space, check=True), "whitespace_or_conflict_marker")
        self.assertFalse(marker.exists())

    def test_cli_uses_only_pinned_objects_and_preserves_index_worktree_objects_and_refs(self):
        candidate = self.branch(12, {"added": "value\n"})
        self.git("checkout", "-q", "main")
        (self.repo / "staged").write_text("staged", encoding="utf-8")
        self.git("add", "staged")
        (self.repo / "shared").write_text("dirty", encoding="utf-8")

        def snapshot():
            return (self.git("show-ref"), self.git("rev-parse", "HEAD"), self.git("diff"),
                    self.git("diff", "--cached"), self.git("count-objects", "-v"),
                    (self.repo / ".git/index").read_bytes())

        before = snapshot()
        command = [sys.executable, "-I", "-B", prediction.__file__, "--repo", self.repo,
                   "--base", *self.base, "--candidate", *candidate, "--preflight"]
        output = subprocess.run(command, env=dict(os.environ, GIT_DIR="/unusable"),
                                capture_output=True, check=True, timeout=20)
        result = json.loads(output.stdout)
        self.assertEqual(result, self.predict(candidate, check=True))
        self.assertEqual(before, snapshot())
        self.assertEqual(result["steps"][0]["tree"], self.git("rev-parse", candidate[2] + "^{tree}"))
        command[command.index("--base") + 2] = "0" * 40
        failure = subprocess.run(command, capture_output=True, timeout=20)
        self.assertEqual(failure.returncode, 1)
        self.blocked(json.loads(failure.stdout), "stale_or_missing_ref")
