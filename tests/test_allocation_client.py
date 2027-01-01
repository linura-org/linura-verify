"""B5 counterexamples where a terminal state or even the complete D5 transcript agrees."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import allocation_client as client, allocation_provenance as audit, native, r0  # noqa: E402


class Handles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.units = client.inputs()
        cls.data, cls.products, cls.packet, cls.verdicts, cls.scope = client.prepare(cls.units)
        cls.source = cls.units["client.rs"]
        cls.program = client.Parser(cls.source).extract()

    def test_equal_observations_wrong_handle(self):
        erased = (("alloc", "buf", 8), ("shared", "buf"), ("shared", "buf"),
                  ("release", "buf", "shared"), ("release", "buf", "shared"),
                  ("realloc", "buf", 16), ("release", "buf", "owner"))
        self.assertEqual(audit.audit(erased)["buf"], (2, 16, False, 0, False))
        good = self.program.trace(8, 16)
        self.assertEqual(audit.audit_handles(good), audit.audit(erased)["buf"])
        bad = client.Parser(self.products["duplicate"][0]).extract().trace(8, 16)
        self.assertEqual(bad[3], bad[4])
        self.assertEqual(audit.audit_handles(bad[:4]), (1, 8, True, 1, False))
        for events in (bad[:5], bad):
            with self.assertRaisesRegex(audit.ProvenanceError, "inactive handle"):
                audit.audit_handles(events)
        baseline = self.products["baseline"][1]
        for name, (source, observed) in self.products.items():
            program = client.Parser(source).extract()
            self.assertEqual(observed == baseline, name in {"baseline", "reordered", "duplicate"})
            self.assertEqual(client.compliant(program, observed, baseline), name in {"baseline", "reordered"})

    def test_full_prefix_and_control_matrix(self):
        rows = json.loads(self.packet)
        verdicts = json.loads(self.verdicts)
        trials = {tuple((e["op"], e["generation"], e["arg"]) for e in row): result
                  for row, result in zip(rows, verdicts, strict=True)}
        self.assertEqual((len(rows), len(trials), sum(verdicts)), (368, 368, 160))
        for sizes in client.SIZES:
            trace = self.program.trace(*sizes)
            self.assertEqual(len(trace), 17)
            for i in range(1, 18):
                self.assertIs(trials[trace[:i]], True)
            for changed in client.controls(trace):
                self.assertIs(trials[changed], False)
                self.assertTrue(client.accepts(changed[:-1]) or len(changed) == 1)
        # Growth invalidates the epoch independently of the serial.
        original = self.program.trace(19, 32)
        for i in (9, 11, 14, 15, 16):
            action, epoch, token = original[i]
            self.assertEqual(epoch, 2)
            with self.assertRaisesRegex(audit.ProvenanceError, "stale"):
                audit.audit_handles(original[:i] + ((action, 1, token),))

    def test_multiple_growth_and_fresh_serials(self):
        trace = (("alloc", 0, 1), ("share", 1, 1), ("finish", 1, 1),
                 ("grow", 1, 2), ("grow", 2, 4), ("borrow", 3, 2))
        self.assertEqual(audit.audit_handles(trace), (3, 4, True, 0, True))
        for event in (("write", 2, 2), ("write", 3, 1), ("grow", 3, 8), ("finish", 3, 1)):
            self.assertFalse(client.accepts(trace + (event,)))
        released = trace + (("close", 3, 2),)
        for handle in (1, 2, 4):
            self.assertFalse(client.accepts(released + (("share", 3, handle),)))
        self.assertTrue(client.accepts(released + (("share", 3, 3),)))

    def test_malformed_and_bounds(self):
        initial = ("alloc", 0, audit.MAX_SIZE)
        valid = (initial,) + tuple(("grow", g, 1) for g in range(1, audit.MAX_EVENTS))
        self.assertEqual(audit.audit_handles(valid), (audit.MAX_EVENTS, 1, True, 0, False))
        for bad in ((), [initial], (list(initial),), (("alloc", False, 1),),
                    (("alloc", 0, True),), (("alloc", 0, -1),), (("alloc", 0, audit.MAX_SIZE + 1),),
                    (initial, ("drop", 1, False)), (initial, ("drop", 1, 1)),
                    (initial, ("grow", 1)), (initial, ("other", 1, 1)),
                    (initial, ("write", 1, None)), valid + (("drop", audit.MAX_EVENTS, 0),)):
            with self.assertRaises(audit.ProvenanceError):
                audit.audit_handles(bad)

    def test_unmapped_rust_changes_fail_closed(self):
        for old, new in ((b"view[at]", b"view[0]"), (b"finish(first", b"finish(other"),
                         (b"let second", b"let first"), (b"reserve_exact", b"reserve"),
                         (b"reserve_exact(extra)", b"reserve_exact(extra + 2)"),
                         (b"&mut bytes[at]", b"&mut bytes[0]"), (b"*slot = value", b"*slot = 0"),
                         (b"pub fn edit", b"#[cfg(any())] pub fn edit")):
            edited = self.source.replace(old, new)
            self.assertNotEqual(edited, self.source)
            with self.assertRaises(r0.SourceError):
                client.Parser(edited).extract()
        for source in (self.source + b"fn extra() {}", self.source + b" " * r0.MAX_SOURCE):
            with self.assertRaises(r0.SourceError):
                client.Parser(source).extract()

    def test_exact_observations_and_mutation_boundaries(self):
        self.assertEqual(len(self.data), 4 * 2560)
        self.assertEqual(len(set(client.cases())), 2560)
        n, extra, at, value = 8, 8, 7, 255
        row = client.observation(self.program, n, extra, at, value)
        prefix = bytes(7) + b"\xff"
        self.assertEqual(row, bytes([0, 1, 0, 0, 8, 0, 8]) + b"\0\0\xff" + bytes(6) + prefix
                         + bytes([0, 0, 1, 0, 16, 8, 16]) + prefix
                         + b"\xff\xff\0" + bytes(6 + 8) + bytes([0, 0, 0, 1, 0, 16]))
        for name, differing in (("extra_byte", [28, 30, 61]), ("wrong_byte", [9, 23, 38, 39, 40, 41, 55])):
            mutant = client.Parser(self.products[name][0]).extract()
            actual = client.observation(mutant, n, extra, at, value)
            self.assertEqual([i for i, (x, y) in enumerate(zip(row, actual, strict=True)) if x != y], differing)

    def test_measurement_binds_subject_and_context(self):
        observed = {client.PHASE: self.scope}
        client.validate(observed)
        for field in self.scope:
            with self.assertRaisesRegex(ValueError, "missing or stale"):
                client.validate({client.PHASE: self.scope | {field: True}})
        with patch.object(native, "HOST", "other"), self.assertRaisesRegex(ValueError, "stale"):
            client.validate(observed)
        with patch.object(client.a4, "read_crate", return_value={"client.rs": self.source}):
            with self.assertRaisesRegex(ValueError, "inventory"):
                client.inputs()


if __name__ == "__main__":
    unittest.main()
