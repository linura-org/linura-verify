"""Adversarial body inventory and disconnected-call controls."""

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import body_inventory as inventory  # noqa: E402


class BodyInventoryTests(unittest.TestCase):
    SOURCE = b"""fn main() { helper(); }
fn helper() { if true { return; } panic!(\"fault\"); }
fn disconnected() { loop { break; } }
"""

    def test_inventory_preserves_bodies_edges_and_disconnected_code(self):
        report = inventory.inventory({"fixture.rs": self.SOURCE}, ("main",))
        self.assertEqual([body["name"] for body in report["bodies"]], ["main", "helper", "disconnected"])
        self.assertEqual(report["edges"]["main"], ("helper",))
        self.assertEqual(report["disconnected"], ("disconnected",))
        self.assertEqual(report["unresolved"], ())
        self.assertIn("if", report["bodies"][1]["controls"])
        self.assertIn("panic!", report["bodies"][1]["exits"])

    def test_missing_roots_and_unresolved_calls_fail_closed(self):
        with self.assertRaises(ValueError):
            inventory.inventory({"fixture.rs": b"fn main() { missing(); }"}, ("other",))
        report = inventory.inventory({"fixture.rs": b"fn main() { missing(); }"}, ("main",))
        self.assertEqual(report["unresolved"], ("missing",))

    def test_duplicate_and_unclosed_bodies_fail_closed(self):
        for text in (b"fn main() {} fn main() {}", b"fn main() { if true {"):
            with self.assertRaises(ValueError):
                inventory.inventory({"fixture.rs": text}, ("main",))

    def test_negative_controls_are_distinct_and_bounded(self):
        controls = inventory.controls(self.SOURCE)
        self.assertEqual(len(controls), 3)
        self.assertEqual(len(set(controls)), 3)
        for changed in controls:
            self.assertLessEqual(len(changed), len(self.SOURCE))

    def test_repository_entry_requires_a_real_profile(self):
        root = Path(__file__).resolve().parents[1]
        if (root / "profiles/lifetime/calls.rs").is_file():
            report = inventory.repository_inventory(root)
            self.assertIn("main", {body["name"] for body in report["bodies"]})


if __name__ == "__main__":
    unittest.main()
