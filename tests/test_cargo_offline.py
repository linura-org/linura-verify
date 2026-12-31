"""Adversarial checks for the offline Cargo phase boundary."""

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import cargo_offline  # noqa: E402


class CargoOffline(unittest.TestCase):
    def setUp(self):
        self.fingerprint = "a" * 64
        self.rows = [dict(phase=name, outcome="completed", offline=True,
                          fingerprint=self.fingerprint, command=["cargo", name])
                     for name in cargo_offline.PHASES]

    def test_complete_ordered_inventory_passes(self):
        cargo_offline.validate_records(self.rows, self.fingerprint)

    def test_missing_failed_duplicate_or_reordered_phase_is_rejected(self):
        for change in (self.rows[:-1],
                       [dict(self.rows[0], outcome="timeout"), *self.rows[1:]],
                       [*self.rows[:2], self.rows[1], *self.rows[3:]],
                       [self.rows[1], self.rows[0], *self.rows[2:]]):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    cargo_offline.validate_records(change, self.fingerprint)

    def test_scope_and_command_are_bound(self):
        for key, value in (("offline", False), ("fingerprint", "b" * 64),
                           ("command", ["cargo", 3])):
            changed = [dict(row) for row in self.rows]
            changed[2][key] = value
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    cargo_offline.validate_records(changed, self.fingerprint)

    def test_environment_requires_offline_distinct_absolute_dirs(self):
        good = {"CARGO_NET_OFFLINE": "true", "CARGO_HOME": "/tmp/cache",
                "CARGO_TARGET_DIR": "/tmp/target"}
        cargo_offline.validate_environment(good)
        for key, value in (("CARGO_NET_OFFLINE", "false"), ("CARGO_HOME", "relative"),
                           ("CARGO_TARGET_DIR", "/tmp/cache")):
            bad = dict(good, **{key: value})
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    cargo_offline.validate_environment(bad)

    def test_fingerprint_rejects_symlink_and_tracks_source_changes(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml"):
                (root / name).write_text(name)
            (root / "crates").mkdir()
            source = root / "crates" / "main.rs"
            source.write_text("fn main() {}")
            first = cargo_offline.input_fingerprint(root)
            self.assertEqual(len(first), 64)
            source.write_text("fn main() { panic!() }")
            self.assertNotEqual(first, cargo_offline.input_fingerprint(root))
            (root / "crates" / "link.rs").symlink_to(root / "Cargo.toml")
            with self.assertRaises(ValueError):
                cargo_offline.input_fingerprint(root)


if __name__ == "__main__":
    unittest.main()
