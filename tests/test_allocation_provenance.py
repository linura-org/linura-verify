"""B5 allocation identity, provenance and aliasing controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import allocation_provenance as provenance  # noqa: E402


class AllocationProvenanceTests(unittest.TestCase):
    def test_positive_trace_preserves_generation_and_terminal_state(self):
        self.assertEqual(provenance.corpus()["buf"], (2, 16, False, 0, False))

    def test_negative_controls_are_all_rejected(self):
        self.assertTrue(provenance.validate_controls())
        for trace in provenance.controls().values():
            with self.assertRaises(provenance.ProvenanceError):
                provenance.audit(trace)

    def test_aliases_must_be_released_before_owner_reallocation(self):
        trace = (("alloc", "x", 4), ("shared", "x"), ("release", "x", "shared"),
                 ("realloc", "x", 9), ("release", "x", "owner"))
        self.assertEqual(provenance.audit(trace)["x"], (2, 9, False, 0, False))

    def test_malformed_and_unknown_events_fail_closed(self):
        for trace in ((), (("alloc", "x", 0),), (("unknown", "x"),),
                      (("alloc", "x", 4), ("release", "x", "bad")), (([], "x"),),
                      (("alloc", [], 4),), (("alloc", "x", 4), ("release", "x", []))):
            with self.assertRaises(provenance.ProvenanceError):
                provenance.audit(trace)

    def test_write_requires_the_current_exclusive_alias(self):
        with self.assertRaises(provenance.ProvenanceError):
            provenance.audit((("alloc", "x", 4), ("write", "x")))
        good = (("alloc", "x", 4), ("mutable", "x"), ("write", "x"),
                ("release", "x", "mutable"), ("release", "x", "owner"))
        self.assertFalse(provenance.audit(good)["x"][2])


if __name__ == "__main__":
    unittest.main()
