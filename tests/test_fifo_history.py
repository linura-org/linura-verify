"""Finite call histories, independent witness checking and bounded comparison controls."""

from collections import Counter
from itertools import permutations
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples.fifo_history import call, pop, push  # noqa: E402
from tools import evidence, fifo_checks, fifo_history as fifo, native  # noqa: E402


class Histories(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.controls = dict(fifo_checks.controls())

    def test_examples(self):
        for result, names in (
                ("feasible", {"overlap", "two-copies", "empty", "reordered", "full", "non-greedy", "six"}),
                ("impossible", {"too-early", "duplicate-removal", "lifo", "false-empty", "false-full", "overflow",
                                "six-drop"}),
                ("invalid", {"zero-capacity", "id", "tie", "overlap-thread", "backwards", "instant"}),
                ("unsupported", {"outside"})):
            self.assertEqual({name for name, h in self.controls.items() if fifo.diagnose(h) == result}, names)

    def test_shuffles_and_observations(self):
        schedules = list(fifo_checks.schedules())
        self.assertEqual(len(schedules), 70)
        self.assertEqual(len(set(schedules)), 70)
        for a, b in schedules:
            self.assertEqual(sorted(a + b), list(range(8)))
            self.assertEqual(tuple(sorted(a)), a)
            self.assertEqual(tuple(sorted(b)), b)
        cases = list(fifo_checks.exhaustive())
        self.assertEqual(len(cases), 70 * 2 * 36)
        self.assertEqual(len({evidence.canonical(h) for _, h in cases}), len(cases))
        results = Counter(fifo.diagnose(h) for _, h in cases)
        self.assertEqual(results, {"feasible": 332, "impossible": 4708})
        results.update(fifo.diagnose(h) for h in self.controls.values())
        details = dict(schedules=70, calls=fifo.LIMIT, cases=len(cases) + len(self.controls), results=dict(results))
        fifo_checks.validate_measurement({"c1.histories": details})
        for bad in (None, {}, dict(details, cases=len(cases)), dict(details, schedules=69),
                    dict(details, results=dict(results, unsupported=True)),
                    dict(details, results=dict(results, invalid=0))):
            with self.assertRaises(ValueError):
                fifo_checks.validate_measurement({"c1.histories": bad})

    def test_witness_binds_observations_and_real_time(self):
        self.assertEqual(fifo.verify_order(self.controls["six"], list(range(6))), (9,))
        self.assertEqual(fifo.verify_order(self.controls["overlap"], [10, 20]), ())
        self.assertEqual(fifo.verify_order(self.controls["non-greedy"], [1, 2, 0, 3]), ())
        for name, order in (("too-early", [10, 20]), ("overlap", [20, 10]), ("overlap", [10, 10]),
                            ("overlap", [10]), ("overlap", [10, 20, 30]), ("six", [False, 1, 2, 3, 4, 5]),
                            ("duplicate-removal", [10, 20, 30]), ("lifo", [1, 0, 2]), ("outside", list(range(7)))):
            with self.subTest(name=name, order=order), self.assertRaises(ValueError):
                fifo.verify_order(self.controls[name], order)

    def test_value_multiplicity_and_capacity(self):
        # One successful and one rejected push of zero grant exactly one successful pop.
        ops = [push(0), push(0, False), pop(0), pop(None)]
        calls = [call(k, 0, k * 2, k * 2 + 1, action) for k, action in enumerate(ops)]
        history = dict(capacity=1, calls=calls)
        self.assertEqual(fifo.diagnose(history), "feasible")
        self.assertEqual(fifo.diagnose(dict(history, capacity=2)), "impossible")
        self.assertEqual(fifo.diagnose(dict(history, calls=calls[:3] + [dict(calls[-1], action=pop(0))])),
                         "impossible")
        self.assertEqual(fifo.diagnose(dict(history, calls=[call(0, 0, 0, 1, pop(0))])), "impossible")

    def test_order_and_renaming_invariance(self):
        for name in ("non-greedy", "two-copies", "duplicate-removal", "too-early", "full", "lifo"):
            case = self.controls[name]
            expected = fifo.diagnose(case)
            renamed = [dict(c, id=100 - c["id"], start=c["start"] * 9 + 12, finish=c["finish"] * 9 + 12)
                       for c in case["calls"]]
            for order in permutations(renamed):
                self.assertEqual(fifo.diagnose(dict(case, calls=list(order))), expected)

    def test_bad_inputs_are_invalid(self):
        good = call(0, 0, 0, 1, push(3))
        for bad in (None, {}, dict(good, id=True), dict(good, thread=-1), dict(good, finish=None),
                    dict(good, extra=0), dict(good, action=push(-1)), dict(good, action=push(0, 1)),
                    dict(good, action=pop(False)), dict(good, action={"pop": {}}),
                    dict(good, action=pop(None) | push(0))):
            self.assertEqual(fifo.diagnose(dict(capacity=1, calls=[bad])), "invalid")
        for bad in (None, {}, dict(capacity=True, calls=[]), dict(capacity=2, calls=None)):
            self.assertEqual(fifo.diagnose(bad), "invalid")

    def test_output_is_complete_and_witness_checked(self):
        cases = [("a", self.controls["overlap"]), ("b", self.controls["too-early"])]
        yes = dict(caseId=0, result="feasible", order=[10, 20])
        no = dict(caseId=1, result="impossible", order=[])
        encode = evidence.canonical
        expected = encode(yes) + encode(no)
        self.assertEqual(fifo_checks.compare(cases, expected), {"feasible": 1, "impossible": 1})
        for bad in (expected[:-1], encode(yes), encode(no) + encode(yes), encode(yes) * 2, expected + encode(no),
                    encode(dict(yes, caseId=False)) + encode(no), encode(dict(yes, order=[20, 10])) + encode(no),
                    encode(yes) + encode(dict(no, result="invalid")), encode(yes) + encode(dict(no, order=[0])),
                    encode(yes).replace(b'{"caseId":', b'{"caseId":0,"caseId":') + encode(no)):
            with self.assertRaises(ValueError):
                fifo_checks.compare(cases, bad)
        self.assertTrue({"lean/FifoHistory.lean", "tools/fifo_history.py", "tools/fifo_checks.py"}
                        .isdisjoint(native.CONSUMER_INPUTS))


if __name__ == "__main__":
    unittest.main()
