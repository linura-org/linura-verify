"""Whole appends must preserve both published bytes and scanning after a refusal."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffered_scanner as pipe, field_sequence, r0, whole_append as whole  # noqa: E402


class Appends(unittest.TestCase):
    def test_exact_capacity_including_zero(self):
        for cap in pipe.CAPACITIES:
            for used in range(cap + 1):
                old = bytes(range(used))
                rest = bytes(cap-used)
                for size in range(cap+3):
                    trial = b"x" * size
                    start, result, retry = whole.history(cap, 0, (old, trial, rest))
                    self.assertTrue(start[0])
                    if size > cap - used:
                        self.assertEqual(result, (False, *start[1:]))
                        self.assertEqual(retry, (True, old + rest, field_sequence.observe(0, old + rest)))
                    else:
                        self.assertEqual(result[:2], (True, old + trial))
                self.assertEqual(list(whole.history(cap, 0, (old, rest, b"")))[2][:2], (True, old + rest))

    def test_false_reply_hides_a_published_partial_header(self):
        batches = (b"\0\0", b"\1\0x", b"\0\0")
        before, refused, retried = whole.history(4, 0, batches)
        self.assertEqual(refused, (False, *before[1:]))
        self.assertEqual(retried[1], bytes(4))
        for mode in ("total", "unchecked"):
            _, leak, later = whole.history(4, 0, batches, mode)
            self.assertEqual(leak[0], refused[0])
            self.assertEqual(leak[1], b"\0\0\1\0")
            self.assertEqual(leak[2][-6:], bytes([2, 0, 2, 0, 0, 0]))
            self.assertNotEqual(leak[2], refused[2])
            self.assertFalse(later[0])

    def test_nested_child_fault_survives_rejection_and_retry(self):
        child = field_sequence.frame(b"\xfe\xff")
        before, middle, final = whole.history(8, 1, (child, b"\0" * 5, b"\0" * 4))
        self.assertEqual([before[0], middle[0], final[0]], [True, False, True])
        self.assertEqual(before[2], middle[2])
        self.assertEqual(before[2], final[2])
        self.assertEqual(before[2][-6:], bytes([1, 0, 2, 0, 0, 0]))
        self.assertNotEqual(before[1], final[1])

    def test_no_permutation_can_hide_behind_the_receipt(self):
        data = (b"\1\0x", b"\0\0", b"")
        good = list(whole.history(8, 0, data))
        reverse = list(whole.history(8, 0, data, forward=False))
        self.assertEqual([row[0] for row in good], [row[0] for row in reverse])
        self.assertNotEqual(good[-1][2], reverse[-1][2])

    def test_complete_source_inventory_and_guards(self):
        raw = whole.materials()["append.rs"]
        variants = dict(whole.variants(raw))
        self.assertEqual(len(variants), 8)
        self.assertEqual(variants["remaining"], (raw, dict(guard="remaining", forward=True)))
        for text in (raw + b"fn fake() {}", raw.replace(b"as_slice", b"shadow"),
                     raw.replace(b"return false", b"return true"), b"/*" + raw + b"*/",
                     raw.replace(b"push(byte)", b"push(0)"), raw.replace(b"is_err()", b"is_ok()"),
                     raw.replace(b"batch.iter()", b"batch.iter().skip(1)")):
            with self.assertRaises(r0.SourceError):
                whole.Parser(text).project()
        with self.assertRaises(ValueError):
            list(whole.variants(variants["strict"][0]))

    def test_invalid_profiles_are_not_refusals(self):
        args = (b"", b"", b"")
        for cap, depth, batches in ((True, 1, args), (3, 0, args), (1, 256, args),
                                    (4, True, args), (0, 0, args[:2]), (2, 1, (b"", b"", None))):
            with self.assertRaisesRegex(ValueError, "malformed"):
                list(whole.history(cap, depth, batches))

    def test_each_value_and_limit_exercised(self):
        accepted, rejected = set(), set()
        sizes = set()
        for cap, depth, batches in whole.cases():
            for batch, (ok, view, _) in zip(batches, whole.history(cap, depth, batches), strict=True):
                (accepted if ok else rejected).update(batch)
                sizes.add((cap, len(view)))
        self.assertEqual(accepted, set(range(256)))
        self.assertEqual(rejected, accepted)
        self.assertEqual(sizes, {(cap, size) for cap in pipe.CAPACITIES for size in range(cap + 1)})

    def test_measurement_cannot_detach_the_scanner(self):
        scope, base = whole.current()
        self.assertEqual((scope["cases"], scope["refused"], scope["retry"]), (18070, 20763, 3418))
        self.assertEqual(scope["controls"]["total"]["leaked"], 3873)
        self.assertEqual(scope["controls"]["unchecked"]["leaked"], 6731)
        self.assertEqual(scope["controls"]["remaining-reverse"]["silent"], 7512)
        rows = {whole.PHASE: scope, pipe.PHASE: base}
        whole.validate(rows)
        with patch.object(whole, "current", return_value=(scope, base)):
            for key, entry in rows.items():
                with self.assertRaisesRegex(ValueError, "stale"):
                    whole.validate(rows | {key: None})
                for field in entry:
                    with self.assertRaisesRegex(ValueError, "stale"):
                        whole.validate(rows | {key: entry | {field: False}})


if __name__ == "__main__":
    unittest.main()
