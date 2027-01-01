"""A subloan is relative to the most recent live span, including empty spans."""

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, shared_views, span_reborrow as sub  # noqa: E402


class Subloans(unittest.TestCase):
    def test_owner_fit_does_not_imply_parent_fit(self):
        # The owner has four bytes. Only one starting at position 1 is lent.
        self.assertEqual(sub.oracle(4, 1, 1, 1, 1, 0, 0, 0),
                         bytes([2, 22, 0, 0, 0, 0, 0, 0, 0, 0, 2, 22, 1, 249, 22, 41, 60]))
        # The empty end is usable for another empty subloan.
        self.assertEqual(sub.oracle(4, 1, 1, 1, 0, 0, 0, 0)[:12],
                         bytes([2, 22, 1, 0, 1, 0, 1, 0, 1, 0, 2, 22]))
        self.assertEqual(sub.oracle(0, 0, 0, 0, 0, 0, 0, 0), bytes([1, 0]*6 + [0]))
        self.assertEqual(sub.oracle(0, 1, 0, 0, 0, 0, 0, 0), bytes(13))

    def test_three_distinct_origins_and_sibling(self):
        self.assertEqual(sub.oracle(4, 1, 3, 1, 2, 1, 1, 0),
                         bytes([2, 22, 2, 41, 2, 60, 2, 41, 2, 41, 2, 22, 1, 249, 22, 41, 60]))
        self.assertEqual(sub.oracle(4, 1, 3, 1, 2, 1, 1, 1)[:6], bytes([2, 41, 2, 60, 1, 0]))
        self.assertEqual(sub.oracle(4, 1, 3, 1, 1, 0, 2, 0)[:6], bytes([2, 22, 2, 41, 0, 0]))
        for bad in (-1, 256, True, 0.0):
            with self.assertRaises(ValueError):
                sub.oracle(4, 0, 4, bad, 0, 0, 0, 0)

    def test_corpus_and_surviving_ancestors(self):
        data, expected = sub.corpus()
        self.assertEqual(len(data), 8*15170)
        rows = list(sub.cases())
        self.assertEqual(len(set(rows)), 15170)
        pos = escapes = 0
        for n, a, b, c, d, e, f, i in rows:
            record = expected[pos:pos+n+13]
            self.assertEqual(record[:2], record[10:12])
            self.assertEqual(record[2:4], record[6:8])
            self.assertEqual(record[2:4], record[8:10])
            if a+b <= n and c+d > b and a+c+d <= n:
                escapes += 1
                self.assertEqual(record[2:6], bytes(4))
            pos += n + 13
        self.assertEqual(escapes, 616)
        self.assertEqual(pos, len(expected))
        with patch.object(sub, "cases", return_value=rows[:-1]), self.assertRaises(ValueError):
            sub.corpus()

    def test_distinct_compiler_controls_keep_both_sets_required(self):
        self.assertEqual(list(sub.CONTROLS), ["valid", "E0502", "E0505", "E0382", "E0515"])
        for code, text in sub.CONTROLS.items():
            self.assertNotEqual(text, shared_views.CONTROLS[code])
            self.assertIn("subloan", text)
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(native, "run_tool") as runner:
                for controls in (shared_views.CONTROLS, sub.CONTROLS):
                    wrong = dict(controls)
                    del wrong["E0505"]
                    with self.assertRaises(ValueError):
                        shared_views.compile_controls(Path(tmp), {}, wrong)
                runner.assert_not_called()

    def test_benchmark_rejects_missing_stale_or_flat_measurements(self):
        row = sub.measurement(sub.sources(native.ROOT), *sub.corpus())
        good = dict.fromkeys(sub.PHASES, row)
        sub.validate(good)
        for key in sub.PHASES:
            with self.assertRaises(ValueError):
                sub.validate({p: row for p in sub.PHASES if p != key})
        for key in ("subject", "batch", "trials", "controls"):
            changed = deepcopy(row)
            changed[key] = 24400 if key == "trials" else "b"*64
            with self.assertRaises(ValueError):
                sub.validate(dict.fromkeys(sub.PHASES, changed))
        paths = {f"lean/{m}.lean" for m in sub.MODEL} | {
            "tools/span_reborrow.py", "tools/reborrow_source_map.py", "profiles/reborrow/corpus.rs", "profiles/borrow/views.rs"}
        self.assertTrue(paths.isdisjoint(native.CONSUMER_INPUTS))
