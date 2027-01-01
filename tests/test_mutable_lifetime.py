"""Caller-level regression for mutable leases crossing a helper."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import mutable_lifetime as lifetime  # noqa: E402


class MutableLifetimeTests(unittest.TestCase):
    def test_helper_release_invalidates_the_original_lease(self):
        self.assertEqual(lifetime.inspect("stable", ("helper.release",))["status"], "released")
        self.assertEqual(lifetime.inspect("stable", ("helper.add_other",))["status"], "usable")

    def test_outside_effects_are_separate_from_helper_effects(self):
        self.assertEqual(lifetime.inspect("exclusive", ("outside.release",))["status"], "outside_rely")
        self.assertEqual(lifetime.inspect("stable", ("outside.add_other",))["status"], "usable")
        self.assertEqual(lifetime.inspect("shared", ("outside.release",))["status"], "released")

    def test_full_corpus_and_negative_controls_have_distinct_observations(self):
        inputs, expected = lifetime.corpus()
        self.assertEqual(len(list(lifetime.cases())), 255)
        self.assertEqual(len(expected), 4 * 255)
        self.assertGreater(len(inputs), len(expected))
        source = (Path(__file__).parents[1] / "profiles/mutable/lifetime.rs").read_bytes()
        controls = list(lifetime.controls(source))
        self.assertEqual(len(controls), 2)
        self.assertNotEqual(controls[0], source)
        self.assertNotEqual(controls[1], source)

    def test_bad_routes_fail_closed(self):
        for route in (("unknown", ()), ("shared", ("worker.release",)), ("shared", ("helper.release",) * 4)):
            with self.assertRaises(ValueError):
                lifetime.inspect(*route)


if __name__ == "__main__":
    unittest.main()
