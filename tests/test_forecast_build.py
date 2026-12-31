"""Integration forecasts remain disposable even after a successful process exit."""

from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import forecast_build as build  # noqa: E402


class Build(unittest.TestCase):
    def setUp(self):
        self.rows = [[i, "r", f"b{i}", str(i)*40, "main"] for i in range(1, 4)]
        self.queue = dict(candidates=[dict(number=n, ref="refs/remotes/origin/" + branch, commit=sha)
                                      for n, _, branch, sha, _ in self.rows[:2]])
        self.plan = dict(queue=self.queue, status="predicted", steps=[dict(tree="target")])
        self.snapshot = dict(prediction="pin", tree="target", status="materialized")

    def test_recheck_before_reporting(self):
        with patch.object(build.forecast_queue, "forecast", return_value=self.plan) as plan, \
                patch.object(build.predict_build, "snapshot", side_effect=[
                    self.snapshot, dict(self.snapshot, status="unchanged")]) as snapshot, \
                patch.object(build, "sandbox", return_value=["sandbox"]), patch.object(subprocess, "run") as run:
            report = build.run("0"*40, "r", self.rows)
            self.assertEqual(report["status"], "build_completed")
            self.assertTrue(report["advisory_only"])
            plan.assert_called_once_with("0"*40, "r", self.rows[:2])
            self.assertEqual(snapshot.call_args.kwargs, {"verify": "pin"})
            self.assertEqual(run.call_args.kwargs["env"], {})
            self.assertTrue(run.call_args.kwargs["check"])
            self.assertEqual(run.call_args.kwargs["stdout"], subprocess.DEVNULL)

    def test_conflict_and_single_candidate_never_execute(self):
        with patch.object(build, "sandbox") as sandbox:
            self.assertEqual(build.run("0"*40, "r", self.rows[:1])["status"], "no_pair")
            with patch.object(build.forecast_queue, "forecast", return_value={"status": "blocked"}):
                self.assertEqual(build.run("0"*40, "r", self.rows)["status"], "blocked")
            sandbox.assert_not_called()

    def test_failure_and_stale_tree(self):
        with patch.object(build.forecast_queue, "forecast", return_value=self.plan), \
                patch.object(build.predict_build, "snapshot", return_value=self.snapshot), \
                patch.object(build, "sandbox", return_value=["sandbox"]), patch.object(subprocess, "run") as run:
            run.side_effect = subprocess.TimeoutExpired("probe", 1)
            with self.assertRaises(subprocess.TimeoutExpired):
                build.run("0"*40, "r", self.rows)
            run.side_effect = None
            with self.assertRaisesRegex(ValueError, "changed snapshot"):
                build.run("0"*40, "r", self.rows)

    def test_sandbox_has_no_network_or_writable_source(self):
        with patch.object(build.shutil, "which", return_value="/tools/rustup"):
            args = build.sandbox(build.native.ROOT, Path("/scratch"))
        self.assertIn("--unshare-net", args)
        self.assertIn("--disable-userns", args)
        self.assertIn("--clearenv", args)
        cc = args.index("/etc/alternatives/cc")
        self.assertEqual(args[cc-2:cc], ["--symlink", "/usr/bin/gcc"])
        self.assertNotIn("/etc", args)
        self.assertEqual(args[args.index("/work") - 2], "--ro-bind")
        self.assertEqual(args[-2:], ["/usr/bin/make", "check"])
