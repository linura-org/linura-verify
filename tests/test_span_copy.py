"""A10 ordered copies. Separate status, source preservation and complete destination effects."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import mutable_checks, native, pair_program as pair, replay, span_copy as copy  # noqa: E402


class SpanCopy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = mutable_checks.sources(native.ROOT)
        cls.selection = pair.prepare(cls.inputs["views.rs"], replay.identity(cls.inputs))[-1]
        cls.units, cls.scope = copy.prepare(cls.inputs, cls.selection)
        cls.cases = list(copy.trials())

    def test_exact_domain_replays_all_prior_requests(self):
        self.assertEqual(self.cases[:2278], list(pair.cases()))
        self.assertEqual((len(self.cases), len(set(self.cases))), (2318, 2318))
        data = self.units["data"]
        self.assertEqual(len(data), len(self.cases) * 40)
        text = json.loads(self.units["packet"])
        for i, (row, parameters) in enumerate(zip(self.cases, text, strict=True)):
            self.assertEqual(parameters, dict(zip("nabcd", row, strict=True)))
            self.assertEqual(data[i*40:i*40+40], b"".join(v.to_bytes(8, "little") for v in row))

    def test_snapshot_without_using_the_registry(self):
        answer = self.units["output/strict"]
        pos = count = 0
        for n, a, b, c, d in self.cases:
            # Positive intersection rules out both ownership grants.
            overlap = max(a, c) < min(a+b, c+d)
            ok = a+b <= n and c+d <= n and b == d and not overlap
            row = answer[pos:pos+n+1]
            self.assertEqual(len(row), n+1)
            self.assertEqual(row[0], int(ok))
            for i, byte in enumerate(row[1:]):
                self.assertEqual(byte, a+i-c if ok and c <= i < c+d else i)
            pos += n + 1
            count += ok
        self.assertEqual((count, pos, len(answer)), (105, 15336, 15336))

    def test_distinct_faults_and_a_valid_rewrite(self):
        self.assertEqual(self.scope["mismatches"], {
            "short": [46, 118], "reverse": [18, 1064], "first": [18, 1064],
            "swapped": [46, 118], "empty": [59, 0], "denied": [1838, 1],
        })
        self.assertEqual(self.units["output/equivalent"], self.units["output/strict"])
        self.assertEqual(len({self.units["output/" + k] for k in ("strict", *copy.SITES)}), 7)
        for key in ("short", "reverse", "first", "swapped"):
            changed = copy.observe((8, 4, 4, 0, 4), key)
            expected = copy.observe((8, 4, 4, 0, 4), "strict")
            self.assertEqual(changed[0], expected[0])
            self.assertNotEqual(changed[1:], expected[1:])
        self.assertEqual(copy.observe((4, 4, 0, 4, 0), "strict"), bytes([1, 0, 1, 2, 3]))
        self.assertEqual(copy.observe((4, 0, 3, 1, 3), "strict"), bytes([0, 0, 1, 2, 3]))

    def test_reject_stale_combined_and_missing_sites(self):
        for key in ("strict", *copy.SITES):
            code = self.units["code/" + key]
            self.assertEqual(copy.project(code), key)
            with self.assertRaises(ValueError):
                copy.project(code + b"\n")
            if key != "strict":
                with self.assertRaises(ValueError):
                    copy.programs(code)
        changed = self.units["code/swapped"].replace(*copy.SITES["first"])
        with self.assertRaises(ValueError):
            copy.project(changed)
        with self.assertRaises(ValueError):
            copy.observe((0, 0, 0, 0, 0), "unknown")

    def test_failed_inventory_budget_or_control(self):
        with patch.object(copy, "trials", return_value=self.cases[:-1]), self.assertRaisesRegex(ValueError, "corpus"):
            copy.corpus()
        with patch.object(native, "MAX_PACKET", len(self.units["data"])-1), self.assertRaisesRegex(ValueError, "observations"):
            copy.corpus()
        observe = copy.observe
        with patch.object(copy, "observe", side_effect=lambda row, key: observe(row, "strict")):
            with self.assertRaisesRegex(ValueError, "ineffective"):
                copy.corpus()

    def test_selection_and_copy_rows_share_the_checked_inputs(self):
        rows = {pair.PHASE: self.selection, copy.PHASE: self.scope}
        copy.validate(rows)
        for key, scope in rows.items():
            with self.assertRaises(ValueError):
                copy.validate({key: scope})
            for field in scope:
                with self.assertRaises(ValueError):
                    copy.validate(rows | {key: scope | {field: None}})
        with self.assertRaisesRegex(ValueError, "detached"):
            copy.prepare(self.inputs | {"views.rs": b""}, self.selection)


if __name__ == "__main__":
    unittest.main()
