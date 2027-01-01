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

    def test_event_arities_and_stale_tags_are_never_ignored(self):
        for end, event in ((1, ("shared", "buf")), (3, ("mutable", "buf")), (4, ("write", "buf"))):
            prefix = provenance.CORPUS[:end]
            provenance.audit(prefix + (event,))
            for extra in (None, 1, [], "ignored"):
                with self.assertRaises(provenance.ProvenanceError):
                    provenance.audit(prefix + (event + (extra,),))
        for index, event in enumerate(provenance.CORPUS):
            with self.assertRaises(provenance.ProvenanceError):
                provenance.audit(provenance.CORPUS[:index] + (event[:-1],))

    def test_bounds_and_types(self):
        name = "b" * provenance.MAX_NAME
        maximum = (("alloc", name, provenance.MAX_SIZE),) + (("shared", name),) * (provenance.MAX_EVENTS - 1)
        self.assertEqual(provenance.audit(maximum)[name][3], provenance.MAX_EVENTS - 1)
        for trace in (maximum + (("shared", name),), [maximum[0]], (list(maximum[0]),)):
            with self.assertRaises(provenance.ProvenanceError):
                provenance.audit(trace)
        for bad in ("", " ", " buf", "non-ascii-ä", "buf\n", name + "b"):
            with self.assertRaises(provenance.ProvenanceError):
                provenance.audit((("alloc", bad, 1),))
        for size in (True, False, 0, -1, 1.0, [], provenance.MAX_SIZE + 1):
            for operation, prefix in (("alloc", ()), ("realloc", provenance.CORPUS[:1])):
                with self.assertRaises(provenance.ProvenanceError):
                    provenance.audit(prefix + ((operation, "buf", size),))

    def test_shared_counts_and_generation_order_are_per_trace(self):
        prefix = (("alloc", "a", 1), ("alloc", "b", 2), ("shared", "a"), ("shared", "a"),
                  ("mutable", "b"), ("write", "b"), ("release", "a", "shared"))
        self.assertEqual(provenance.audit(prefix), {"a": (1, 1, True, 1, False), "b": (2, 2, True, 0, True)})
        for bad in (("release", "a", "owner"), ("release", "b", "owner"), ("release", "b", "shared"),
                    ("release", "a", "mutable"), ("mutable", "a"), ("realloc", "b", 3), ("write", "a")):
            with self.assertRaises(provenance.ProvenanceError):
                provenance.audit(prefix + (bad,))
        end = prefix + (("release", "a", "shared"), ("realloc", "a", 3), ("release", "b", "mutable"),
                        ("realloc", "b", 7), ("release", "b", "owner"))
        self.assertEqual(provenance.audit(end), {"a": (3, 3, True, 0, False), "b": (4, 7, False, 0, False)})
        for bad in (("alloc", "b", 9), ("mutable", "b"), ("shared", "b"), ("release", "a", "shared")):
            with self.assertRaises(provenance.ProvenanceError):
                provenance.audit(end + (bad,))

    def test_control_prefixes_are_valid_and_terminal_rejections_are_specific(self):
        reasons = {"shared_mutable": "mutable alias", "mutable_shared": "shared alias",
                   "mutable_mutable": "mutable alias", "use_after_release": "use after release",
                   "realloc_with_alias": "reallocation with live", "double_release": "use after release",
                   "shared_write": "write without", "owner_with_alias": "owner release with",
                   "stale_tag": "wrong argument count"}
        self.assertEqual(provenance.controls().keys(), reasons.keys())
        for label, trace in provenance.controls().items():
            provenance.audit(trace[:-1])
            with self.assertRaisesRegex(provenance.ProvenanceError, reasons[label]):
                provenance.audit(trace)

    def test_write_requires_the_current_exclusive_alias(self):
        with self.assertRaises(provenance.ProvenanceError):
            provenance.audit((("alloc", "x", 4), ("write", "x")))
        good = (("alloc", "x", 4), ("mutable", "x"), ("write", "x"),
                ("release", "x", "mutable"), ("release", "x", "owner"))
        self.assertFalse(provenance.audit(good)["x"][2])


if __name__ == "__main__":
    unittest.main()
