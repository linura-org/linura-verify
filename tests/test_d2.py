"""Peak storage proposals use live shapes, independent of work and frame totals."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, d1, d2, native  # noqa: E402


ONE = [0, 2, 0, 1]


class Peaks(unittest.TestCase):
    def test_return_releases_child_slots(self):
        leaf = ["child", [2], [ONE, [7, 2], [1, 0], [12]]]
        call = [[10], [6, 0, 2, 0]]
        twice = ["twice", [2], [*call, *call, [2], [12]]]
        self.assertEqual(d2.propose([leaf, twice]), [[1, 2], [2, 3]])
        self.assertEqual(d1.propose([leaf, twice])[-1][1], 4)

    def test_suspended_callers_and_argument_transfer(self):
        rows = [["bump", [2, 2], [[1, 0], ONE, [2], [12]]]]
        for i in range(32):
            rows.append([str(i), [2, 2], [ONE, [1, 0], [10], [11, 2], [6, i, 2, 1], [2], [12]]])
        self.assertEqual(d2.propose(rows), [[i + 2, 2 * (i + 1)] for i in range(33)])

    def test_independent_arms_and_delayed_use_of_local(self):
        leaf = ["child", [2], [ONE, [7, 2], [1, 0], [12]]]
        body = ["choice", [2, 1], [[1, 0], [5], ONE, ONE, ONE, [2], [2],
                                  [8], [10], [6, 0, 2, 0], [9], [7, 2], [1, 0], [12]]]
        self.assertEqual(d2.propose([leaf, body]), [[1, 2], [3, 4]])

    def test_invalid_states(self):
        for ops in ([], [[2]], [[5]], [[8]], [[9]], [[7, 2]], [[10]], [[11, 2]], [[10], [11, 2]],
                    [[10], ONE], [[10], [6, 0, 2, 0]], [ONE, ONE], [ONE, [5], ONE, [8], [9]],
                    [ONE, [5], ONE, [8], ONE, [8]], [[13]]):
            with self.subTest(ops=ops), self.assertRaises(ValueError):
                d2.propose([["entry", [2], [*ops, [12]]]])

    def test_mutated_arithmetic_preserves_costs_and_signature(self):
        self.assertNotIn("tools/d2.py", native.CONSUMER_INPUTS)
        entries = [["sum", [2, 2], [[1, 0], ONE, [2], [12]]]]
        totals, peaks = d1.propose(entries), d2.propose(entries)
        d2.substitute(entries)
        self.assertEqual(entries[0][2][2], [3])
        self.assertEqual((d1.propose(entries), d2.propose(entries)), (totals, peaks))

    def test_scope_and_phase_isolation(self):
        target = dict(subject="graph", image={"bytes": 1})
        rows = {"f3.replay": target, "a5.replay": dict(subject="graph", entries=1)}
        for name in ("d1", "d2"):
            rows[name + ".controls"] = dict(checker=name)
            rows[name + ".replay"] = dict(target, checker=name, entries=1)
        benchmark.validate_resources(rows)
        for key in ("d2.controls", "d2.replay"):
            with self.assertRaises(ValueError):
                benchmark.validate_resources({k: v for k, v in rows.items() if k != key})
        for change in (dict(image={"bytes": True}), dict(subject="other"), dict(checker="d1"), dict(entries=True)):
            with self.assertRaises(ValueError):
                benchmark.validate_resources(rows | {"d2.replay": rows["d2.replay"] | change})
        with self.assertRaises(ValueError):
            benchmark.validate_resources(rows | {"d2.controls": rows["d1.controls"], "d2.replay": rows["d1.replay"]})
