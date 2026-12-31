"""Read the whole queue without turning a path overlap into merge permission."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import queue_overlap as scan  # noqa: E402


REPO = "example/project"
A = "1" * 40
B = "2" * 40


def row(n, branch, oid):
    return [n, REPO, branch, oid, "main"]


class Input(unittest.TestCase):
    def test_limit_and_malformed_inputs(self):
        rows = [row(i, f"pr-{i}", f"{i:040x}") for i in range(1, 101)]
        self.assertEqual(len(scan.pins(REPO, A, rows)), 101)
        for bad in (None, {}, [[]], rows + [row(101, "extra", B)], rows[::-1],
                    [row(True, "one", B)], [row(1, "one", "2" * 39)],
                    [row(1, "one", A)], [row(1, "main", B)], [row(1, "../bad", B)],
                    [row(1, "one", B), row(2, "one", "3" * 40)],
                    [[1, "fork/project", "one", B, "main"]], [[1, REPO, "one", B, "other"]]):
            with self.subTest(bad=str(bad)[:70]), self.assertRaises(ValueError):
                scan.pins(REPO, A, bad)

    def test_missing_terminator_or_excessive_paths(self):
        self.assertEqual(scan.paths("a\nb\0c\0"), {"a\nb", "c"})
        with self.assertRaises(ValueError):
            scan.paths("unfinished")
        with patch.object(scan, "MAX_PATHS", 1), self.assertRaises(ValueError):
            scan.paths("a\0b\0")


@unittest.skipUnless(shutil.which("git"), "requires Git for disposable history")
class History(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.git("init", "--quiet", "--template=", "--object-format=sha1")
        self.base = self.commit("main", {"common": "v1", "docs/decisions/0001-base.md": "base"})

    def git(self, *args):
        env = dict(scan.ENV, GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                   GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        return subprocess.check_output(["git", "-C", self.root, "-c", "core.hooksPath=" + os.devnull,
                                        *args], env=env, text=True, timeout=10).strip()

    def commit(self, branch, files, parent=None):
        if parent:
            self.git("checkout", "--detach", "-q", parent)
        for name, value in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value + "\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", branch)
        oid = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/" + branch, oid)
        return oid

    def cli(self, rows, base=None):
        return subprocess.run([sys.executable, "-I", "-B", scan.__file__, REPO, base or self.base],
                              input=json.dumps(rows), cwd=self.root, capture_output=True,
                              text=True, timeout=20)

    def test_blocked_front_does_not_hide_later_decision_collisions(self):
        main = self.commit("main", {"common": "landed"}, self.base)
        first = self.commit("first", {"common": "conflict"}, self.base)
        next_head = self.commit("other", {"docs/decisions/0087-other.md": "test"}, self.base)
        last = self.commit("last", {"docs/decisions/87-last.md": "another", "common": "third",
                                   "unused.py": "raise SystemExit(1)"}, self.base)
        rows = [row(3, "first", first), row(4, "other", next_head), row(8, "last", last)]
        before = self.git("rev-parse", "HEAD")
        result = self.cli(rows, main)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report, scan.scan(self.root, REPO, main, rows))
        self.assertTrue(report["advisory_only"])
        self.assertEqual(report["queue"], rows)
        self.assertEqual(report["candidates"][0]["shared_with_main"], ["common"])
        self.assertEqual(report["candidates"][2]["shared_with_earlier"], [[3, 1]])
        self.assertEqual(report["competing_decisions"], [
            dict(number=87, claims=[[4, "docs/decisions/0087-other.md"],
                                    [8, "docs/decisions/87-last.md"]])])
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_ancestry_in_both_directions_and_already_owned_number(self):
        a = self.commit("one", {"docs/decisions/0001-new.md": "new"}, self.base)
        b = self.commit("two", {"part2": "y"}, a)
        for rows, index, earlier, reversed_order in (
            ([row(10, "one", a), row(12, "two", b)], 1, 10, []),
            ([row(10, "two", b), row(12, "one", a)], 0, 12, [12]),
        ):
            data = scan.scan(self.root, REPO, self.base, rows)
            self.assertEqual(data["candidates"][index]["contains_heads"], [earlier])
            self.assertEqual(data["candidates"][index]["reversed_dependencies"], reversed_order)
            self.assertIn(["main", "docs/decisions/0001-base.md"], data["competing_decisions"][0]["claims"])

    def test_inherited_decision_path_is_one_claim(self):
        a = self.commit("one", {"docs/decisions/0002-new.md": "new"}, self.base)
        b = self.commit("two", {"part2": "y"}, a)
        report = scan.scan(self.root, REPO, self.base, [row(1, "one", a), row(2, "two", b)])
        self.assertEqual(report["competing_decisions"], [])
        self.assertEqual(report["candidates"][1]["contains_heads"], [1])

    def test_missing_pin_stale_base_and_stale_head_emit_no_partial_report(self):
        a = self.commit("one", {"one": "x"}, self.base)
        for result in (self.cli([row(1, "one", B)]), self.cli([], A), self.cli([row(1, "absent", a)])):
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

    def test_late_branch_update_invalidates_the_entire_scan(self):
        head = self.commit("one", {"one": "x"}, self.base)
        original = scan.decisions

        def advance(repo, rev):
            result = original(repo, rev)
            if rev == head:
                self.git("update-ref", "refs/remotes/origin/one", self.base)
            return result

        with patch.object(scan, "decisions", side_effect=advance), self.assertRaisesRegex(ValueError, "stale"):
            scan.scan(self.root, REPO, self.base, [row(1, "one", head)])

    def test_git_output_and_aggregate_path_limits(self):
        head = self.commit("one", {"one": "x"}, self.base)
        rows = [row(1, "one", head)]
        with patch.object(scan, "MAX_GIT_BYTES", 1), self.assertRaisesRegex(ValueError, "oversized"):
            scan.scan(self.root, REPO, self.base, rows)
        with patch.object(scan, "MAX_TOTAL_PATHS", 0), self.assertRaisesRegex(ValueError, "too many"):
            scan.scan(self.root, REPO, self.base, rows)

    def test_empty_and_bounded_history(self):
        self.assertEqual(scan.scan(self.root, REPO, self.base, [])["candidates"], [])
        a = self.commit("one", {"one": "x"}, self.base)
        with patch.object(scan, "MAX_COMMITS", 0), self.assertRaisesRegex(ValueError, "too many"):
            scan.scan(self.root, REPO, self.base, [row(1, "one", a)])
