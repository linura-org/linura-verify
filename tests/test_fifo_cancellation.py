"""C4 distinguishes a withdrawn call from a missing response, including failed calls."""

from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.fifo_history import pop, push  # noqa: E402
from tools import evidence, fifo_cancellation as c, reference_checks  # noqa: E402


class Cancellation(unittest.TestCase):
    def test_schedule_inventory(self):
        rows = list(c.shuffles())
        self.assertEqual(len(rows), 1160)
        self.assertEqual(len({evidence.canonical(r) for r in rows}), len(rows))
        for cap, xs in rows:
            self.assertIsNotNone(c.sweep(cap, xs))
            self.assertEqual(set(c.timeline(xs)), {(event, i) for i, x in enumerate(xs)
                                                   for event in c.POINTS if x[event] is not None})
            for i, x in enumerate(xs):
                # Deleting any observed response or cancellation-only acknowledgement is fatal.
                change = dict(cancel=None) if x["turn"] is None else dict(reply=None)
                self.assertIsNone(c.sweep(cap, xs[:i] + [dict(x, **change)] + xs[i + 1:]))

    def test_controls(self):
        cases = list(c.controls())
        self.assertEqual(len(set(name for name, _, _ in cases)), 24)
        results = {name: c.sweep(cap, xs) for name, cap, xs in cases}
        self.assertEqual({k: v for k, v in results.items() if v is not None},
                         {"empty": [], "middle-withdrawal": [], "repeated": [7, 7]})

    def test_withdrawal_and_late_failure(self):
        a = dict(c.attempt(0, 0, "ordinary", [0, 3, 5]), reply=push(0))
        b = dict(c.attempt(1, 4, "late", [1, 6, 8, 10]), reply=push(4, False))
        w = c.attempt(2, None, "early", [2, 4, 7])
        self.assertEqual(c.sweep(1, [a, b, w]), [0])
        self.assertIsNone(c.sweep(2, [a, b, w]))
        self.assertIsNone(c.sweep(1, [a, dict(b, reply=None), w]))
        read = dict(c.attempt(3, None, "late", [11, 12, 13, 14]), thread=2, reply=pop(0))
        self.assertEqual(c.sweep(1, [a, b, w, read]), [])
        self.assertIsNone(c.sweep(1, [a, b, w, dict(read, reply=pop(None))]))

    def test_domain_and_time(self):
        a = dict(c.attempt(0, None, "late", [1, 3, 4, 7]), reply=pop(None))
        self.assertEqual(c.sweep(1, [a]), [])
        for field, value in product((*c.POINTS, "id", "thread", "item"), (-1, True, 0.0, "1")):
            self.assertIsNone(c.sweep(1, [dict(a, **{field: value})]))
        for field, value in (("start", 6), ("finish", 0), ("turn", 4), ("cancel", 7),
                             ("reply", pop(False)), ("extra", None)):
            self.assertIsNone(c.sweep(1, [dict(a, **{field: value})]))
        self.assertIsNone(c.sweep(True, [a]))
        self.assertIsNone(c.sweep(1, [dict(a, item=0, reply=push(0, 1))]))

    def test_exact_replies(self):
        rows = [("refusal", {}, dict(queue=None)), ("empty", {}, dict(queue=[]))]
        good = [evidence.canonical(dict(caseId=i, **out)) for i, (_, _, out) in enumerate(rows)]
        reference_checks.compare_fields(rows, good, stage="C4")
        for changed in (good[::-1], good[:1], good + good, [good[0], b'{"caseId":1,"queue":null}']):
            with self.assertRaises(ValueError):
                reference_checks.compare_fields(rows, changed, stage="C4")

    def test_measurement_identity(self):
        rows = c.corpus()
        details = c.measurement(rows, evidence.canonical([case for _, case, _ in rows]))
        c.validate({c.PHASE: details})
        for key in details:
            with self.assertRaises(ValueError):
                c.validate({c.PHASE: dict(details, **{key: 0})})
