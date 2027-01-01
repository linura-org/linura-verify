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
        inputs, expected, *faults = lifetime.corpus()
        self.assertEqual(len(set([expected, *faults])), 3)
        self.assertEqual(len(list(lifetime.cases())), 255)
        self.assertEqual(len(expected), 4 * 255)
        self.assertGreater(len(inputs), len(expected))
        source = (Path(__file__).parents[1] / "profiles/mutable_call/lifetime.rs").read_bytes()
        controls = list(lifetime.controls(source))
        self.assertEqual(len(controls), 2)
        self.assertNotEqual(controls[0], source)
        self.assertNotEqual(controls[1], source)

    def test_bad_routes_fail_closed(self):
        for route in (("unknown", ()), ("shared", ("worker.release",)), ("shared", ("helper.release",) * 4)):
            with self.assertRaises(ValueError):
                lifetime.inspect(*route)



    def test_denial_precedes_use_and_other_slot_is_disjoint(self):
        for event in ("outside.release", "outside.add_other"):
            for prefix in ((), ("helper.release",)):
                self.assertEqual(lifetime.inspect("exclusive", (*prefix, event))["status"], "outside_rely")
        self.assertEqual(lifetime.inspect("stable", ("outside.add_other",) * 3)["status"], "usable")
        self.assertEqual(lifetime.inspect("shared", ("outside.release",) * 3)["status"], "released")
        self.assertEqual(lifetime.inspect("stable", ("helper.release", "outside.add_other"))["status"],
                         "released")

    def test_fault_transcripts_and_stale_identity(self):
        corpus = lifetime.corpus()
        self.assertEqual([sum(a != b for a, b in zip(corpus[1][2::4], mutant[2::4], strict=True))
                          for mutant in corpus[2:]], [61, 115])
        files = lifetime.sources()
        scope = lifetime.measurement(files, *corpus)
        rows = {key: scope for key in lifetime.PHASES}
        lifetime.validate(rows | {"mutable.model": {}})
        for key in rows:
            with self.assertRaises(ValueError):
                lifetime.validate({k: v for k, v in rows.items() if k != key})
            for name in ("lifetime.rs", "views.rs", "tools/mutable_views.py"):
                stale = lifetime.measurement(files | {name: b"changed"}, *corpus)
                with self.assertRaises(ValueError):
                    lifetime.validate(rows | {key: stale})
            for field in scope:
                with self.assertRaises(ValueError):
                    lifetime.validate(rows | {key: scope | {field: None}})


if __name__ == "__main__":
    unittest.main()
