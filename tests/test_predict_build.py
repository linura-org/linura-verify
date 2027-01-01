"""Disposable Git fixtures for advisory full-prefix source materialization."""

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import predict_build as build, predict_integration as forecast  # noqa: E402


@unittest.skipUnless(sys.platform == "linux" and shutil.which("git", path=os.defpath),
                     "the optional offline predictor requires Linux Git")
class Snapshots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        help_text = subprocess.run(["git", "merge-tree", "-h"], env=forecast.ENV,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
        if b"--write-tree" not in help_text.stdout:
            raise unittest.SkipTest("Git merge-tree --write-tree unavailable")

    def git(self, *args):
        return forecast.text(self.repo, *args)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo, self.out = self.root / "source", self.root / "output"
        self.repo.mkdir()
        self.git("init", "--template=", "-q", "-b", "main")
        (self.repo / "input").write_bytes(b"base\n")
        self.base = ("refs/heads/main", self.commit())
        self.first = self.branch(1, "dir/a")

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "test")
        return self.git("rev-parse", "HEAD")

    def branch(self, number, name, data=b"new\n"):
        self.git("checkout", "-qb", f"pr{number}", "main")
        path = self.repo / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        return str(number), f"refs/heads/pr{number}", self.commit()

    def run_cli(self, candidates, verify=None, success=True):
        args = [sys.executable, "-I", "-B", build.__file__, "--repo", self.repo,
                "--out", self.out, "--base", *self.base]
        for candidate in candidates:
            args.extend(["--candidate", *candidate])
        if verify is not None:
            args.extend(["--verify", verify])
        proc = subprocess.run(args, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0 if success else 1, (proc.stderr, proc.stdout))
        result = json.loads(proc.stdout)
        self.assertIs(result["advisory_only"], True)
        if not success:
            self.assertEqual(result["status"], "blocked")
            self.assertNotIn("prediction", result)
        return result

    def test_changed_runtime_invalidates_materialization_and_revalidation(self):
        with patch.object(forecast, "runtime", side_effect=["a"*64, "b"*64]), self.assertRaises(forecast.Blocked):
            build.snapshot(self.repo, self.base, [self.first], self.out)
        self.assertFalse(self.out.exists())
        original = build.snapshot(self.repo, self.base, [self.first], self.out)
        with patch.object(forecast, "runtime", return_value="b"*64), self.assertRaises(forecast.Blocked) as error:
            build.snapshot(self.repo, self.base, [self.first], self.out, verify=original["prediction"])
        self.assertEqual(error.exception.details["reason"], "prediction_changed")

    def test_cli_three_squashes_and_reordered_same_tree(self):
        queue = [self.first, self.branch(2, "b"), self.branch(3, "c")]
        original = self.run_cli(queue)
        self.assertEqual(original["status"], "materialized")
        self.assertEqual(original["steps"], forecast.predict(self.repo, self.base, queue)["steps"])
        self.assertEqual(original["tree"], original["steps"][-1]["tree"])
        self.assertEqual(original["files"], 4)
        self.assertFalse((self.out / ".git").exists())
        self.assertEqual((self.out / "dir/a").read_bytes(), b"new\n")
        checked = self.run_cli(queue, original["prediction"])
        self.assertEqual(checked, dict(original, status="unchanged"))
        blocked = self.run_cli(queue[::-1], original["prediction"], success=False)
        self.assertEqual(blocked["failure"]["reason"], "prediction_changed")
        self.run_cli(queue, "0" * 64, success=False)
        self.run_cli(queue, success=False)  # No overwrite, including an identical tree.

    def test_raw_export_attributes_binary_and_executable_are_inert(self):
        marker = self.root / "ran"
        (self.repo / ".gitattributes").write_bytes(b"raw export-ignore\nrun.py export-subst\n")
        (self.repo / "raw").write_bytes(b"\x00\xff\r\n")
        script = self.repo / "run.py"
        script.write_text(f"# $Format:%H$\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\n")
        script.chmod(0o755)
        candidate = (*self.first[:2], self.commit())
        result = build.snapshot(self.repo, self.base, [candidate], self.out)
        self.assertEqual((self.out / "raw").read_bytes(), b"\x00\xff\r\n")
        self.assertEqual((self.out / "run.py").read_bytes(), script.read_bytes())
        self.assertEqual(stat.S_IMODE((self.out / "run.py").stat().st_mode), 0o755)
        self.assertFalse(marker.exists())
        (self.out / "run.py").chmod(0o644)
        with self.assertRaises(forecast.Blocked):
            build.snapshot(self.repo, self.base, [candidate], self.out, verify=result["prediction"])

    def test_added_removed_changed_linked_or_redirected_entries(self):
        original = build.snapshot(self.repo, self.base, [self.first], self.out)
        path = self.out / "dir/a"

        def rejected():
            with self.assertRaises((forecast.Blocked, OSError)):
                build.snapshot(self.repo, self.base, [self.first], self.out, verify=original["prediction"])

        path.write_bytes(b"old\n")
        rejected()
        path.unlink()
        rejected()
        path.symlink_to(self.repo / "dir/a")
        rejected()
        path.unlink()
        os.link(self.repo / "dir/a", path)
        rejected()
        path.unlink()
        path.write_bytes(b"new\n")
        (self.out / "extra").mkdir()
        rejected()
        (self.out / "extra").rmdir()
        path.parent.rename(self.root / "original")
        path.parent.symlink_to(self.root / "original")
        rejected()

    def test_conflict_size_and_unsupported_git_entries(self):
        second = self.branch(2, "input", b"x")
        third = self.branch(3, "input", b"y")
        self.assertEqual(self.run_cli([second, third], success=False)["failure"]["reason"], "conflict")
        self.run_cli([self.first, second, third, third], success=False)
        self.run_cli([self.branch(4, "bad\\name")], success=False)
        self.run_cli([self.branch(5, "huge", b"x" * (build.MAX_FILE + 1))], success=False)
        self.git("checkout", "-qb", "link", "main")
        (self.repo / "redirect").symlink_to(self.root)
        self.run_cli([("6", "refs/heads/link", self.commit())], success=False)
        self.git("checkout", "-qb", "module", "main")
        self.git("update-index", "--add", "--cacheinfo", "160000", self.first[2], "child")
        self.git("commit", "-qm", "gitlink")
        self.run_cli([("7", "refs/heads/module", self.git("rev-parse", "HEAD"))], success=False)
        self.assertFalse(self.out.exists())

    def test_bounds_and_output_redirection(self):
        for limit in ("MAX_BYTES", "MAX_ENTRIES"):
            with patch.object(build, limit, 1), self.assertRaises(forecast.Blocked):
                build.snapshot(self.repo, self.base, [self.first], self.out)
            self.assertFalse(self.out.exists())
        alias = self.root / "alias"
        alias.symlink_to(self.root)
        for out in (alias / "other", self.repo / "output"):
            with self.assertRaises(forecast.Blocked):
                build.snapshot(self.repo, self.base, [self.first], out)
            self.assertFalse(out.exists())

    def test_stale_ref_after_copy_discards_partial_output(self):
        transfer = build.transfer

        def changed(*args):
            transfer(*args)
            self.git("update-ref", self.first[1], self.base[1])

        with patch.object(build, "transfer", side_effect=changed), self.assertRaises(forecast.Blocked):
            build.snapshot(self.repo, self.base, [self.first], self.out)
        self.assertFalse(self.out.exists())

    def test_changed_base_and_head_block_post_test_verification(self):
        token = self.run_cli([self.first])["prediction"]
        self.git("update-ref", self.base[0], self.first[2])
        self.run_cli([self.first], token, success=False)
        self.git("update-ref", self.base[0], self.base[1])
        self.git("commit", "--allow-empty", "-qm", "same tree, changed head")
        self.run_cli([self.first], token, success=False)
        self.run_cli([(*self.first[:2], self.git("rev-parse", "HEAD"))], token, success=False)
