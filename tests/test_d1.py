"""Cross-check D1 proposals independently of the Lean proof and host timings."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, d1, native  # noqa: E402


class Resources(unittest.TestCase):
    def test_shared_body_charged_at_each_call(self):
        leaf = ["id", [2, 2], [[1, 0], [12]]]
        call = [[1, 0], [10], [11, 2], [6, 0, 2, 1]]
        body = ["twice", [2, 2], [*call, [7, 2], *call, [12]]]
        self.assertEqual(d1.propose([leaf, body]), [[1, 0], [11, 5]])

    def test_branch_maxima_are_per_metric_and_include_continuation(self):
        # The longest arm allocates no frame slots. The shorter one calls a unit function.
        leaf = ["idle", [0], [[0, 0, 0, 0], [12]]]
        empty = [0, 0, 0, 0]
        body = ["choose", [0, 1, 2, 2], [[1, 0], [5], [1, 1], [1, 2], [4], [5], empty, [8], empty, [9],
                                  [8], [10], [6, 0, 0, 0], [9], [7, 0], [1, 0], [12]]]
        self.assertEqual(d1.propose([leaf, body]), [[1, 0], [9, 2]])

    def test_unlinked_or_broken_structures_are_never_empty_work(self):
        for ops in ([[5]], [[8]], [[9]], [[5], [9]], [[5], [8], [8]], [[6, 0, 0, 0]],
                    [[6, -1, 0, 0]], [[6]], [[12]], [[13]], []):
            with self.subTest(ops=ops), self.assertRaises(ValueError):
                d1.propose([["entry", [0], [*ops, [12]]]])

    def test_audit_covers_every_component_and_has_no_policy_effect(self):
        self.assertNotIn("tools/d1.py", native.CONSUMER_INPUTS)
        bounds = [[3, 0], [1, 1]]
        report = dict(bounds=bounds, axioms=["propext"])
        d1.audit(report, bounds)
        for change in (dict(bounds=bounds[:1]), dict(bounds=bounds[::-1]), dict(bounds=[[3, 0], [1, True]]),
                       dict(axioms=["Classical.choice"]), dict(disposition="ACCEPTED"), dict(wall_ns=0)):
            with self.assertRaises(ValueError):
                d1.audit(report | change, bounds)

    def test_benchmark_rejects_cross_linked_resource_measurements(self):
        target = dict(subject="graph", image={"bytes": 1})
        scope = dict(target, checker="D1", entries=1)
        measurements = {"f3.replay": target, "a5.replay": dict(subject="graph", entries=1),
                        "d1.controls": dict(checker="D1"), "d2.controls": dict(checker="D2"),
                        "d2.replay": scope | dict(checker="D2")}
        with self.assertRaises(ValueError):
            benchmark.validate_resources(measurements)
        benchmark.validate_resources(measurements | {"d1.replay": scope})
        for change in (dict(image={"bytes": True}), dict(subject="another"), dict(checker="another"),
                       dict(entries=True), dict(entries=0)):
            with self.assertRaises(ValueError):
                benchmark.validate_resources(measurements | {"d1.replay": scope | change})
