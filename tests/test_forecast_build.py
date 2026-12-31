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
            for channel in ("stdin", "stdout", "stderr"):
                self.assertEqual(run.call_args.kwargs[channel], subprocess.DEVNULL)
            self.assertEqual(run.call_args.kwargs["timeout"], 25 * 60)

    def test_forecast_budget_includes_provisioning_and_rechecks(self):
        workflow = (build.native.ROOT / ".github/workflows/forecast.yml").read_text(encoding="utf-8")
        limits = [int(line.split(":")[1]) for line in workflow.splitlines()
                  if line.strip().startswith("timeout-minutes:")]
        self.assertEqual(limits, [35, 10])
        self.assertEqual(limits[0] * 60 - build.CHECK_TIMEOUT_SECONDS, 10 * 60)
        self.assertEqual(limits[1], 10)

    def test_conflict_and_single_candidate_never_execute(self):
        with patch.object(build, "sandbox") as sandbox:
            self.assertEqual(build.run("0"*40, "r", self.rows[:1])["status"], "no_pair")
            with patch.object(build.forecast_queue, "forecast", return_value={"status": "blocked"}):
                self.assertEqual(build.run("0"*40, "r", self.rows)["status"], "blocked")
            sandbox.assert_not_called()

    def test_failure_and_stale_tree(self):
        with patch.object(build.forecast_queue, "forecast", return_value=self.plan), \
                patch.object(build.predict_build, "snapshot", return_value=self.snapshot) as snapshot, \
                patch.object(build, "sandbox", return_value=["sandbox"]) as sandbox, \
                patch.object(subprocess, "run") as run:
            for failure in (subprocess.TimeoutExpired("probe", 25 * 60), subprocess.CalledProcessError(1, "probe")):
                snapshot.reset_mock()
                run.side_effect = failure
                with self.assertRaises(type(failure)):
                    build.run("0"*40, "r", self.rows)
                snapshot.assert_called_once()
                self.assertFalse(sandbox.call_args.args[1].exists())
            run.side_effect = None
            for after in (self.snapshot, dict(self.snapshot, tree="other", status="unchanged")):
                snapshot.side_effect = [self.snapshot, after]
                with self.assertRaisesRegex(ValueError, "changed snapshot"):
                    build.run("0"*40, "r", self.rows)

    def test_prediction_drift_stops_before_entering_sandbox(self):
        with patch.object(build.forecast_queue, "forecast", return_value=self.plan), \
                patch.object(build.predict_build, "snapshot", return_value=dict(self.snapshot, tree="other")), \
                patch.object(build, "sandbox") as sandbox:
            with self.assertRaisesRegex(ValueError, "prediction drift"):
                build.run("0"*40, "r", self.rows)
            sandbox.assert_not_called()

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
        self.assertEqual(args[args.index("--chdir") + 1], "/work")
        writable = [args[i+1:i+3] for i, flag in enumerate(args) if flag == "--bind"]
        self.assertEqual(writable, [[Path("/scratch"), "/tmp"]])
        self.assertIn("--die-with-parent", args)
        self.assertIn("--new-session", args)
        self.assertEqual(args[args.index("--cap-drop") + 1], "ALL")
        self.assertEqual(args[-2:], ["/usr/bin/make", "check"])


    def test_bubblewrap_policy_is_narrow_ephemeral_and_cleaned(self):
        workflow = (build.native.ROOT / ".github/workflows/forecast.yml").read_text(encoding="utf-8")
        self.assertIn('profile $POLICY_NAME /usr/bin/bwrap flags=(unconfined) {', workflow)
        self.assertIn("userns create,", workflow)
        self.assertIn('test "$(stat -c \'%u\' /usr/bin/bwrap)" = 0', workflow)
        self.assertIn('test "$(readlink -f /usr/bin/bwrap)" = /usr/bin/bwrap', workflow)
        self.assertIn('test ! -e "/etc/apparmor.d/$POLICY_NAME"', workflow)
        self.assertIn('refusing to replace an existing AppArmor profile', workflow)
        self.assertIn('trap cleanup_bwrap_policy EXIT', workflow)
        self.assertIn('sudo apparmor_parser -R "$POLICY_PATH"', workflow)
        self.assertIn('if sudo grep -Fqx "$POLICY_NAME (unconfined)" /sys/kernel/security/apparmor/profiles', workflow)
        self.assertNotIn('if grep -Fqx "$POLICY_NAME (unconfined)" /sys/kernel/security/apparmor/profiles', workflow)
        self.assertNotIn('\\n    grep -Fqx "$POLICY_NAME (unconfined)" /sys/kernel/security/apparmor/profiles', workflow)
        add = workflow.index('sudo apparmor_parser -a "$POLICY_PATH"')
        trap = workflow.index('trap cleanup_bwrap_policy EXIT')
        verify = workflow.rindex('sudo grep -Fqx "$POLICY_NAME (unconfined)" /sys/kernel/security/apparmor/profiles')
        self.assertLess(add, trap)
        self.assertLess(trap, verify)
        self.assertNotIn("kernel.apparmor_restrict_unprivileged_userns", workflow)
        self.assertNotIn("systemctl reload apparmor", workflow)
        self.assertNotIn("profile $POLICY_NAME /**", workflow)

    def test_bubblewrap_profile_writer_uses_real_newlines(self):
        workflow = (build.native.ROOT / ".github/workflows/forecast.yml").read_text(encoding="utf-8")
        self.assertIn("printf '%s\\n'", workflow)
        self.assertNotIn("printf '%s\\\\n'", workflow)

    def test_bubblewrap_policy_load_and_cleanup_are_fail_closed(self):
        workflow = (build.native.ROOT / ".github/workflows/forecast.yml").read_text(encoding="utf-8")
        self.assertIn('[[ "$POLICY_NAME" =~ ^[a-zA-Z0-9_-]+$ ]]', workflow)
        self.assertIn('sudo apparmor_parser -a "$POLICY_PATH"', workflow)
        self.assertNotIn('sudo apparmor_parser -r "$POLICY_PATH"', workflow)
        self.assertIn('sudo apparmor_parser -R "$POLICY_PATH"', workflow)
        self.assertIn('source /dev/stdin <<< "$BUBBLEWRAP_PROVISION"', workflow)
        self.assertIn("name: Provision and test the trusted main forecast", workflow)
        self.assertNotIn("<<EOF", workflow)
        read = 'sudo grep -Fqx "$POLICY_NAME (unconfined)" /sys/kernel/security/apparmor/profiles'
        accesses = [line.strip() for line in workflow.splitlines() if '/sys/kernel/security/apparmor/profiles' in line]
        self.assertEqual(accesses, [f'if {read}; then', read])

    def test_bubblewrap_provisioning_probe_and_concurrency_are_pinned(self):
        workflow = (build.native.ROOT / ".github/workflows/forecast.yml").read_text(encoding="utf-8")
        self.assertIn("BUBBLEWRAP_PROVISION_SCRIPT: &bubblewrap_provision |", workflow)
        self.assertEqual(workflow.count("*bubblewrap_provision"), 2)
        self.assertIn("BUBBLEWRAP_VERSION=0.9.0-1ubuntu0.3", workflow)
        self.assertIn('grep -Fxq "Origin: Ubuntu"', workflow)
        self.assertNotIn("AllowInsecure", workflow)
        self.assertNotIn("allow-insecure", workflow.lower())
        self.assertIn("--ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64", workflow)
        self.assertIn("--proc /proc --dev /dev -- /usr/bin/true", workflow)
        self.assertIn("group: ${{ github.event_name == 'pull_request' && format('fifo-forecast-pr-{0}', github.event.pull_request.number) || 'fifo-forecast-main' }}", workflow)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", workflow)
        self.assertIn("  forecast:", workflow)
        self.assertIn("if: github.event_name == 'workflow_run' && github.event.workflow_run.event == 'push'", workflow)
        self.assertIn("  pr-probe:", workflow)
        probe = workflow.split("  pr-probe:", 1)[1]
        self.assertNotIn("actions/checkout", probe)
        self.assertNotIn("make bootstrap", probe)
        self.assertIn("if: github.event_name == 'pull_request'", probe)
        self.assertEqual(workflow.count("timeout-minutes:"), 2)
