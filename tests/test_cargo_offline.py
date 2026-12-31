"""Adversarial checks for the offline Cargo phase boundary."""

from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import benchmark, cargo_offline, native  # noqa: E402

EXPECTED = (
    ("metadata", "cargo metadata --format-version 1 --frozen"),
    ("fmt", "cargo fmt --all -- --check"),
    ("clippy", "cargo clippy --frozen --workspace --all-targets -- -D warnings"),
    ("test.debug", "cargo test --workspace --frozen"),
    ("build.debug", "cargo build --workspace --frozen"),
    ("test.release", "cargo test --workspace --frozen --release"),
    ("build.release", "cargo build --workspace --frozen --release"),
)


class CargoOffline(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve()
        self.env = dict(CARGO_NET_OFFLINE="true", CARGO_HOME=str(self.out / "cargo"),
                        CARGO_TARGET_DIR=str(self.out / "target"))
        self.fingerprint = cargo_offline.input_fingerprint(ROOT)
        self.rows = [dict(phase="cargo." + name, outcome="completed",
                          details=dict(offline=True, fingerprint=self.fingerprint, command=command.split()))
                     for name, command in EXPECTED]

    def test_native_staging_capture_limits(self):
        root = native.stage_sources(self.out)
        self.assertEqual(self.fingerprint, cargo_offline.input_fingerprint(root))
        calls = []

        def run(*command, limit):
            calls.append((list(command), limit))
            return b'{"packages": []}'

        with patch.object(native, "check_workspace") as check:
            cargo = native.cargo_workspace(root, self.env, run)
            check.assert_called_once_with({"packages": []}, root)
        for name, _ in EXPECTED[1:]:
            cargo.execute(name)
        cargo.complete()
        self.assertEqual(calls, [(cmd.split(), 1024 * 1024 if name == "metadata" else None)
                                 for name, cmd in EXPECTED])

    @unittest.skipUnless(sys.platform == "linux", "I1 measures Linux process resources")
    def test_live_measurements(self):
        root = native.stage_sources(self.out)
        cargo = cargo_offline.Inventory(ROOT, root, self.env, Mock())
        samples = []

        def exercise():
            for name, _ in EXPECTED:
                cargo.execute(name)
            cargo.complete()

        benchmark.sample(exercise, {}, samples.append)
        benchmark.summarize(samples)
        rows = samples[0]["measurements"][1:]
        cargo_offline.validate_records(rows, self.fingerprint)
        self.assertEqual([{k: row[k] for k in ("phase", "outcome", "details")} for row in rows], self.rows)

    def test_missing_failed_duplicate_or_reordered_phase_is_rejected(self):
        for change in (self.rows[:-1],
                       [dict(self.rows[0], outcome="timeout"), *self.rows[1:]],
                       [*self.rows[:2], self.rows[1], *self.rows[3:]],
                       [self.rows[1], self.rows[0], *self.rows[2:]]):
            with self.subTest(change=change), self.assertRaises(ValueError):
                cargo_offline.validate_records(change, self.fingerprint)

    def test_scope_and_command_are_bound(self):
        for key, value in (("offline", False), ("offline", 1), ("fingerprint", "b" * 64),
                           ("command", ["cargo", 3]), ("command", ["cargo", "clippy"]),
                           ("command", EXPECTED[-1][1].split()), ("unknown", "extra")):
            changed = deepcopy(self.rows)
            changed[2]["details"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                cargo_offline.validate_records(changed, self.fingerprint)
        changed = deepcopy(self.rows)
        for row in changed:
            row["details"]["fingerprint"] = "b" * 64
        with self.assertRaises(ValueError):
            cargo_offline.validate_records(changed, self.fingerprint)

    def test_environment_requires_offline_distinct_absolute_dirs(self):
        cargo_offline.validate_environment(self.env, self.out)
        for key, value in (("CARGO_NET_OFFLINE", "false"), ("CARGO_HOME", "relative"),
                           ("CARGO_TARGET_DIR", self.env["CARGO_HOME"]),
                           ("CARGO_HOME", str(self.out / "elsewhere"))):
            bad = dict(self.env, **{key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                cargo_offline.validate_environment(bad, self.out)

    def test_fingerprint_bounds_and_source_changes(self):
        root = native.stage_sources(self.out)
        crate = root / "crates" / native.PACKAGE
        for path in (root / "rust-toolchain.toml", root / "Cargo.lock", root / "Cargo.toml",
                     crate / "Cargo.toml", crate / "rustfmt.toml", crate / "src/main.rs"):
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.subTest(path=path):
                self.assertNotEqual(self.fingerprint, cargo_offline.input_fingerprint(root))
            path.write_bytes(original)
        with patch.object(cargo_offline, "MAX_INPUT_BYTES", 8), self.assertRaises(ValueError):
            cargo_offline.input_fingerprint(root)
        with patch.object(cargo_offline, "MAX_FINGERPRINT_INPUTS", 3), self.assertRaises(ValueError):
            cargo_offline.input_fingerprint(root)

    @unittest.skipUnless(os.name == "posix", "requires symbolic links")
    def test_rejects_redirected_inputs_and_build_directories(self):
        (self.out / "cargo").symlink_to(self.out / "target", target_is_directory=True)
        with self.assertRaises(ValueError):
            cargo_offline.validate_environment(self.env, self.out)
        root = native.stage_sources(self.out)
        (root / "crates/link.rs").symlink_to(root / "Cargo.toml")
        with self.assertRaises(ValueError):
            cargo_offline.input_fingerprint(root)

    def test_rejects_wrong_order_and_source_drift_before_or_during_a_command(self):
        root = native.stage_sources(self.out)
        run = Mock(side_effect=lambda *args, **kwargs: (root / "Cargo.lock").write_text("changed"))
        inventory = cargo_offline.Inventory(ROOT, root, self.env, run)
        with self.assertRaises(ValueError):
            inventory.execute("fmt")
        run.assert_not_called()
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            inventory.execute("metadata")
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            native.cargo_workspace(root, self.env, run)
        run.assert_called_once()

    @unittest.skipUnless(sys.platform.startswith("linux"), "I1 measures Linux process resources")
    def test_failures_preserve_exception_and_incomplete_measurement(self):
        root = native.stage_sources(self.out)
        for error, outcome in ((subprocess.CalledProcessError(1, ["cargo"]), "failed"),
                               (subprocess.TimeoutExpired(["cargo"], 1), "timeout"),
                               (KeyboardInterrupt(), "interrupted")):
            samples = []
            inventory = cargo_offline.Inventory(ROOT, root, self.env, Mock(side_effect=error))
            with self.subTest(reason=outcome), self.assertRaises(type(error)) as found:
                benchmark.sample(lambda: inventory.execute("metadata"), {}, samples.append)
            self.assertIs(found.exception, error)
            self.assertEqual([row["outcome"] for row in samples[0]["measurements"]], [outcome, outcome])
            for name in ("metadata", "fmt"):
                with self.assertRaises(ValueError):
                    inventory.execute(name)
            inventory.run.assert_called_once()
            with self.assertRaises(ValueError):
                inventory.complete()


if __name__ == "__main__":
    unittest.main()
