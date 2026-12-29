"""Regression checks for I2 work counts and the boundary with public replay."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, native, scaling  # noqa: E402
from tools.incremental import Fact, Trial, dependencies  # noqa: E402


class Scaling(unittest.TestCase):
    def test_shape_limits_and_work(self):
        cases = {c.name: c for c in scaling.CASES}
        self.assertEqual(len(cases), len(scaling.CASES))
        self.assertEqual({name: c.affected for name, c in cases.items()}, dict(
            small=8, medium=64, chain=256, binary=256, star=256, subtree=64, unchanged=0,
            leaf=1, quarter=64, half=128, all=256, dense=128))
        for name, depth, fanout in (("chain", 255, 1), ("binary", 8, 2), ("star", 1, 255)):
            self.assertEqual(scaling.dimensions(cases[name].graph()),
                             dict(facts=256, edges=255, depth=depth, fanout=fanout, fanin=1))
        self.assertEqual(scaling.dimensions(cases["dense"].graph()),
                         dict(facts=256, edges=14304, depth=255, fanout=64, fanin=64))
        self.assertNotIn("tools/scaling.py", native.CONSUMER_INPUTS)

    def test_observation_binds_order_roles_and_premise_results(self):
        def run(graph):
            order, _ = dependencies(graph)
            return scaling.evaluate(graph, order, {})

        graph = dict(a=Fact(b"0"), b=Fact(b"0"), c=Fact(b"0", (("x", "a"), ("y", "b"))))
        original, digest = run(graph)
        self.assertEqual(run(dict(reversed(graph.items()))), (original, digest))
        self.assertNotEqual(original["a"], original["b"])
        for change in (dict(a=Fact(b"1")), dict(c=Fact(b"0", (("y", "b"), ("x", "a")))),
                       dict(c=Fact(b"0", (("z", "a"), ("y", "b"))))):
            rows, other = run(graph | change)
            self.assertNotEqual(original["c"], rows["c"])
            self.assertNotEqual(digest, other)

    def test_same_counts_with_wrong_roots_fail(self):
        compare = Trial.compare

        def swapped(*args):
            trace = compare(*args)
            if trace["reused"]:
                trace["rechecked"][0], trace["reused"][0] = trace["reused"][0], trace["rechecked"][0]
            return trace

        with patch.object(Trial, "compare", swapped), self.assertRaisesRegex(ValueError, "incorrect trace"):
            scaling.measure(scaling.Case("tiny", 4, range(3, 4), 1), benchmark.phase)

    def test_unnecessary_evaluation_fails_even_if_results_agree(self):
        # Discarding reuse is safe, but would silently spoil the experiment.
        with patch("tools.incremental.closure", side_effect=lambda changed, *indexes:
                   set(indexes[0]) if changed else set()), self.assertRaisesRegex(ValueError, "incorrect selection"):
            scaling.measure(scaling.Case("tiny", 4, range(3, 4), 1), benchmark.phase)

    @patch.object(scaling, "CASES", ())
    def test_rejected_graph_never_reaches_a_callback(self):
        with patch.object(Trial, "compare",
                new=lambda self, graph, roots, evaluate: evaluate((), {})), self.assertRaises(AssertionError):
            scaling.exercise(benchmark.phase)
        with patch.object(Trial, "compare", side_effect=ValueError("other")), \
                self.assertRaisesRegex(ValueError, "wrong I2 rejection"):
            scaling.exercise(benchmark.phase)


@unittest.skipUnless(sys.platform == "linux", "native measurements require Linux")
class Measurements(unittest.TestCase):
    def test_full_matrix_repeats_and_validates_the_first_sample(self):
        samples = []
        for _ in range(2):
            benchmark.sample(lambda: scaling.exercise(benchmark.phase), {}, samples.append)
        self.assertEqual(benchmark.summarize(samples)["runs"], 2)
        observed = {row["phase"]: row["details"] for row in samples[0]["measurements"]}
        scaling.validate(observed)
        self.assertEqual(len(observed), 1 + 12 * 3 + 3)
        for name in ("i2.leaf", "i2.star.full", "i2.half.selective", "i2.cycle", "i2.too_many_facts"):
            partial = observed.copy()
            del partial[name]
            with self.assertRaises(ValueError):
                scaling.validate(partial)
        for name, field, value in (("i2.leaf.selective", "selected", True), ("i2.leaf.full", "reused", 1),
                                   ("i2.binary", "observation", observed["i2.binary"]["baseline"]),
                                   ("i2.leaf", "baseline", observed["i2.star"]["baseline"]),
                                   ("i2.star", "baseline", ""), ("i2.dense", "edges", 255),
                                   ("i2.too_many_premises", "rejection", "cycle")):
            altered = deepcopy(observed)
            altered[name][field] = value
            with self.assertRaises(ValueError):
                scaling.validate(altered)
