"""Controlled observations check the actual order as well as C1 feasibility."""

from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import fifo_history, queue_schedule as q  # noqa: E402


class Scheduled(unittest.TestCase):
    def test_inventory(self):
        rows = list(q.trials())
        self.assertEqual(len(set(rows)), 1848)
        self.assertEqual(len(q.turns(rows)), 13 * len(rows))
        for cap, (a, b) in rows:
            self.assertIn(cap, (1, 2))
            self.assertEqual(sorted(a + b), list(range(12)))
            self.assertEqual(a, tuple(sorted(a)))
            self.assertEqual(b, tuple(sorted(b)))

    def test_cross_thread_overlap_and_order(self):
        times = (tuple(range(0, 12, 2)), tuple(range(1, 12, 2)))
        def run(cap, values):
            return next(q.histories([(cap, times)], bytes(values)))[1]
        one = run(1, [1, 0, 0, 2])
        two = run(2, [1, 0, 1, 1])
        for history in (one, two):
            self.assertEqual(fifo_history.diagnose(history), "feasible")
        # Pop intervals overlap. Another order would explain these values.
        for index, value in ((1, 1), (3, 0)):
            two["calls"][index]["action"]["pop"]["value"] = value
        self.assertEqual(fifo_history.diagnose(two), "feasible")
        with self.assertRaises(ValueError):
            run(2, [1, 1, 1, 0])

    def test_incomplete_or_impossible_transcript(self):
        first = [next(q.trials())]
        self.assertEqual(len(list(q.histories(first, bytes([1, 0, 1, 1])))), 1)
        for row in ([], [1, 0], [1, 0, 1, 1, 0], [2, 0, 1, 1], [1, 3, 1, 1],
                    [1, 0, 1, 0], [0, 0, 1, 1], [1, 2, 1, 1]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                list(q.histories(first, bytes(row)))

    def test_measurement_scope(self):
        workers, histories = q.PHASES
        data = dict(subject="a" * 64, turns=sha256(q.turns(q.trials())).hexdigest(),
                    schedules=q.COUNT, transcript="b" * 64)
        q.validate({workers: data, histories: data})
        for change in (None, {}, dict(data, schedules=True), dict(data, transcript="c" * 64),
                       dict(data, extra=0), dict(data, turns="0" * 64)):
            with self.assertRaises(ValueError):
                q.validate({workers: data, histories: change})
        with self.assertRaises(ValueError):
            q.validate({k: dict(data, turns="0" * 64) for k in q.PHASES})
