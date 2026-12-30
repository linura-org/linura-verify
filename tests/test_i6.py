"""Conformance must never pool targets or make unsupported cases look proved."""

from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.history import example  # noqa: E402
from tools import a1, benchmark, f3, i4, i5, i6, native, verification, verify  # noqa: E402


class Conformance(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        a, b = example(self.root, increment=True)
        self.options = dict(check_conformance=True, objects=self.root / "objects", expect_before=a, expect_after=b)
        self.a, self.b = (self.root / (s + ".json") for s in ("before", "after"))
        self.left, self.right = (json.loads(p.read_bytes()) for p in (self.a, self.b))
        self.row = self.right["entries"][0]
        self.review = i6.Review(self.left, self.right)

    @contextmanager
    def consumer(self, inputs, modules):
        self.assertIn("lean/I6Replay.lean", inputs)
        self.assertEqual(modules[-1], "I6")
        yield "1" * 64, self.root, lambda name: name, None

    def test_pins_and_history_required(self):
        doc = (native.ROOT / "docs/decisions/0029-implementation-conformance.md").read_text()
        with patch.object(i4, "consumer", side_effect=AssertionError):
            for option in ("objects", "expect_before", "expect_after"):
                with self.assertRaises(ValueError):
                    verification.diff(self.a, self.b, **(self.options | {option: None}))
            with self.assertRaises(ValueError):
                verification.diff(self.a, self.b, check_conformance=True)
            for name in ("before", "after"):
                pin = self.options["expect_" + name]
                self.assertIn("--expect-" + name + " " + pin, doc)
            error, code = verify.execute("diff", before=self.a, after=self.b,
                                         **(self.options | {"expect_after": "0" * 64}))
            self.assertEqual((code, error["reason"]), (2, "HISTORY_PIN_MISMATCH"))

    def test_unsupported_is_explicit_and_never_uses_an_archived_proof(self):
        contract = self.row["contract"]
        for change in (dict(semantics="other"), dict(axioms=[]), dict(assumptions={"host": "yes"}),
                       dict(exclusions=[]), dict(open=["extra"]), dict(discharged=["dependency"]),
                       dict(contract={"formula": "credit"})):
            self.assertIsNotNone(i6.unsupported(self.row | change))
        for end, expected in (("3", None), ("4", "domain_limit")):
            inputs = [["i16", "-4", end], ["bool", "0", "1"], ["bool", "0", "1"]]
            self.assertEqual(i6.unsupported(dict(self.row, contract=dict(contract, inputs=inputs))), expected)
        self.row["open"] = ["extra"]
        jobs = i5.prepare(self.options["objects"], (self.left, self.right), i5.model())
        with patch.object(a1, "replay_packet", side_effect=AssertionError):
            scope, rows, _, _ = jobs[2]
            results = self.review.check(None, None, scope, rows)
            self.assertEqual(results, [dict(entry="echo", status="unproved", reason="unsupported_premises")])

    def test_distinct_goals_and_late_error(self):
        seen = []

        def replay(work, isolated, module, data):
            self.assertEqual(module, "I6Replay.lean")
            q, = json.loads(data)
            seen.append(q)
            return [dict(key=q["key"], witness=None if len(seen) <= 2 else [[32778], [0, 32779]], axioms=["propext"])]

        with patch.object(i4, "consumer", self.consumer), patch.object(f3, "replay_table", return_value={}) as structural, \
                patch.object(a1, "replay_packet", side_effect=replay) as calls:
            report = verification.diff(self.a, self.b, **self.options)
            self.assertEqual(structural.call_count, 4)
            self.assertEqual(len({q["key"] for q in seen}), 4)
            self.assertEqual([q["stack"] for q in seen], [False, True, False, True])
            self.assertEqual(seen[-1]["inputs"], [[32748, 32778]])
            self.assertEqual(report["history"]["conformance"], "refuted")
            self.assertEqual(report["implication"], "unproved")
            self.assertNotIn("disposition", report)
            self.assertIn("ranges refuted", verify.human(report))
            self.assertNotIn("conformance unproved", verify.human(report))
            self.assertIn('"value": "11"', verify.human(report))
            calls.side_effect = [[dict(key=q["key"], witness=None, axioms=[])] for q in seen[:3]] + [
                subprocess.TimeoutExpired("replay", 1)]
            error, code = verify.execute("diff", before=self.a, after=self.b, **self.options)
            self.assertEqual((code, error["reason"]), (5, "TIMEOUT"))
            self.assertNotIn("history", error)

    def test_wrong_goal_incomplete_batch_and_bad_witnesses(self):
        jobs = i5.prepare(self.options["objects"], (self.left, self.right), i5.model())
        scope, rows, _, _ = jobs[2]
        for answer in ([], {}, [None, None], [dict(key="wrong", witness=None, axioms=[])]):
            with patch.object(a1, "replay_packet", return_value=answer), self.assertRaises(ValueError):
                self.review.check(None, None, scope, rows)
        q = dict(key="expected")
        valid = dict(q, witness=[[32778], [0, 32779]], axioms=["propext"])
        for update in (dict(key="other"), dict(axioms=["sorryAx"]), dict(status="proved"),
                       *(dict(witness=w) for w in ([], [[], [1]], [[32779], [1]], [[32778], [0, 32778]],
                                                  [[32778], [0, 65536]], [[32778], [True]], [[32778], [2, 0]],
                                                  [[False], [2]], [[32778], []]))):
            with self.assertRaises(ValueError):
                i6.audit(q, valid | update, self.row["contract"])

    def test_each_scope_required_and_unproved_prevents_success(self):
        audits = [dict(side=side, target=target, configuration="scalar", checks=[dict(entry="echo", status="proved")])
                  for side in ("before", "after") for target in ("source", "stack")]
        for invalid in (audits[1:], audits + [audits[0]]):
            with self.assertRaises(ValueError):
                self.review.overall(invalid)
        self.assertEqual(self.review.overall(audits), "proved")
        audits[0]["checks"][0]["status"] = "unproved"
        self.assertEqual(self.review.overall(audits), "unproved")
        audits[1]["checks"][0]["status"] = "refuted"
        self.assertEqual(self.review.overall(audits), "refuted")

    def test_benchmark_controls_required(self):
        data = {"i6.conformance": dict(histories=2, proved=6, refuted=2), "i6.mapping": dict(programs=3, cases=83),
                "i6.controls": dict(entries=5)}
        benchmark.validate_conformance(data)
        for key in data:
            with self.assertRaises(ValueError):
                benchmark.validate_conformance(data | {key: {}})


if __name__ == "__main__":
    unittest.main()
