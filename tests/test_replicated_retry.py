"""Replica claims require the same authenticated commands, independently of final values."""

from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, replicated_retry as replicas  # noqa: E402


class ReplicaTests(unittest.TestCase):
    def test_application_is_order_sensitive_and_repeated_bodies_are_distinct(self):
        inc, scale, reset = [1, 3], [2, 1], []
        for log, n in (([inc, scale], 7), ([scale, inc], 4), ([inc, inc], 6),
                       ([inc, reset, scale], 1), ([reset, reset], 0), ([inc, [2, 2, 4]], 12)):
            self.assertEqual(replicas.register(log), [log, [len(log), n]])

    def test_full_delivery_and_repair_observations(self):
        responses = Counter()
        pairs = 0
        for case in replicas.histories():
            pairs += 1
            self.assertEqual(len(case["peers"]), 2)
            for original, trace, before, applicable, after, fixes in replicas.observe(case):
                self.assertEqual(before, trace[-1][1] if trace else original)
                self.assertEqual(after, fixes[-1][1] if fixes else before)
                previous = original
                for status, view in trace + fixes:
                    responses[status] += 1
                    log, (count, value) = view
                    self.assertEqual(count, len(log))
                    if status == 0:
                        self.assertEqual(previous[0], log[:-1])
                        self.assertEqual(value, log[-1][0]*previous[1][1] + sum(log[-1][1:]) if log[-1] else 0)
                    else:
                        self.assertEqual(previous, view)
                    previous = view
                    if applicable:
                        self.assertEqual(log, case["history"][:count])
                if applicable:
                    self.assertEqual(after, replicas.register(case["history"]))
        self.assertEqual(pairs, 385)
        self.assertEqual(set(responses), set(range(5)))

    def test_repair_needs_every_missing_publication_only(self):
        items = [[1, 3], [2, 1], [1, 3]]
        complete = [replicas.action(0), replicas.action(2, True), replicas.action(2)]
        for retries, count in (([], 1), ([[], [], complete], 1), ([[], complete], 2), ([[], complete, complete], 3)):
            _, _, _, applies, after, fixes = replicas.reference(items, replicas.peer(items[:1], [], retries))
            self.assertEqual(after, replicas.register(items[:count]))
            self.assertEqual(applies, count == 3)
            if retries and count == 1:
                self.assertEqual([status for status, _ in fixes], [4, 4, 4])
            if count == 3:
                self.assertEqual([status for status, _ in fixes], [1, 0, 2, 1, 0, 2])

    def test_fork_and_equal_value_do_not_validate_history(self):
        cases = replicas.witnesses()
        first, other = replicas.observe(cases["fork"])
        self.assertEqual(first[2][1][0], other[2][1][0])
        self.assertNotEqual(first[2][1][1], other[2][1][1])
        self.assertFalse(other[3])
        forged, actual = replicas.observe(cases["same-value"])
        self.assertEqual(forged[4][1], actual[4][1])
        self.assertNotEqual(forged[4][0], actual[4][0])
        self.assertFalse(forged[3])
        self.assertTrue(actual[3])
        replicas.controls()

    def test_metadata_and_consumer_independence(self):
        inputs = replicas.sources()
        self.assertTrue(set(inputs).isdisjoint(native.CONSUMER_INPUTS))
        expected = replicas.measurement(inputs, *replicas.corpus())
        observed = dict.fromkeys(replicas.PHASES, expected)
        replicas.validate(observed)
        for phase in replicas.PHASES:
            with self.assertRaises(ValueError):
                replicas.validate({k: v for k, v in observed.items() if k != phase})
        for key in ("subject", "controls", "cases", "corpus", "expected", "peers"):
            with self.assertRaises(ValueError):
                replicas.validate(dict.fromkeys(replicas.PHASES, dict(expected, **{key: True})))
