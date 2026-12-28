"""Metadata and driver regressions. Real kernel replay runs in make check."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import evidence, native, source_decision as decision  # noqa: E402


class SourceDecisionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        native.copy_inputs(self.root, native.SOURCE_INPUTS)
        self.path = self.root / "contracts/source-cases.json"
        self.values = json.loads(self.path.read_bytes())
        self.build = native.check_units(self.root, lambda *args: args[-1].write_bytes(b"metadata"), "test")
        self.plans = self.plan()
        self.report = dict(scope="R0", packet=sha256(b"packet").hexdigest(), build=self.build, subject="subject",
                           roots=[dict(root=f"Replay.{key}Bridge", cases=deepcopy(self.values[key]),
                                       model=f"Fixtures.{key}Model", spec=f"Fixtures.{key}",
                                       witnesses=f"Fixtures.{key}Cases", axioms=["propext"])
                                  for key in native.ENTRIES])

    def plan(self):
        return decision.plan(self.root, self.build, "subject", "checker", native.HOST, native.ENTRIES)

    def test_complete_graph(self):
        results = decision.complete(self.plans, b"packet", self.report, "checker")
        for entry in native.ENTRIES:
            plan = self.plans[entry]
            row = results[entry]
            evidence.check_chain(plan["request"], plan["graph"], row["bundle"], row["decision"])
            self.assertEqual(row["decision"]["disposition"], "ACCEPTED")
            self.assertEqual([x["claim"] for x in row["decision"]["findings"]], list("BDEFST"))
            self.assertEqual(plan["statements"]["B"]["direction"], "source-to-model")
            self.assertEqual(plan["statements"]["F"]["cases"], self.values[entry])
            self.assertEqual(row["decision"]["audit"], decision.ref("audit", row["audit"]))

    def test_new_clause_replans_and_blocks_old_proof_report(self):
        self.values["remaining"].insert(1, [1, 1, 0])
        self.path.write_bytes(evidence.canonical(self.values))
        new = self.plan()
        for field in ("request", "graph", "statements"):
            self.assertNotEqual(new["remaining"][field], self.plans["remaining"][field])
        with self.assertRaises(ValueError):
            decision.complete(new, b"packet", self.report, "checker")

    def test_untrusted_scope_or_partial_evidence(self):
        for change in (dict(scope="M0"), dict(roots=[]), dict(roots=self.report["roots"][::-1]),
                       dict(packet="other"), dict(subject="other")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                decision.complete(self.plans, b"packet", dict(self.report, **change), "checker")
        with self.assertRaises(ValueError):
            decision.complete(self.plans, b"packet", self.report, "another checker")

    def test_invalid_cases(self):
        for rows in ([], [[1, 2]], [[0, 1, True]], [[1.0, 2, 3]], [[1, -1, 0]], [[1, 0, 256]],
                     [[1, 1, 0], [1, 1, 1]], [[2, 2, 0], [1, 1, 0]], [[x, 0, x] for x in range(17)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.path.write_bytes(evidence.canonical(dict(self.values, remaining=rows)))
                self.plan()

    def test_omitted_reordered_or_mixed_graph(self):
        for mutation in ("remove", "swap", "substitute"):
            plans = deepcopy(self.plans)
            nodes = plans["remaining"]["graph"]["nodes"]
            if mutation == "remove":
                nodes.pop(0)
            if mutation == "swap":
                nodes.reverse()
            if mutation == "substitute":
                nodes[0] = plans["credit"]["graph"]["nodes"][0]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                decision.complete(plans, b"packet", self.report, "checker")
