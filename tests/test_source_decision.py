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


class SourceFixture:
    subject = sha256(b"subject").hexdigest()
    checker = sha256(b"checker").hexdigest()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        native.copy_inputs(self.root, native.SOURCE_INPUTS)
        self.path = self.root / "contracts/source-cases.json"
        self.values = json.loads(self.path.read_bytes())
        self.build = native.check_units(self.root, lambda *args: args[-1].write_bytes(b"metadata"), "test")
        self.plans = self.plan()
        self.report = dict(scope="R0", packet=sha256(b"packet").hexdigest(), build=self.build, subject=self.subject,
                           roots=[dict(root=f"Replay.{key}Bridge", cases=deepcopy(self.values[key]),
                                       model=f"Fixtures.{key}Model", spec=f"Fixtures.{key}",
                                       witnesses=f"Fixtures.{key}Cases", axioms=["propext"])
                                  for key in native.ENTRIES])

    def plan(self):
        return decision.plan(self.root, self.build, self.subject, self.checker, native.HOST, native.ENTRIES)

    def complete(self, plans, packet, report, checker=None):
        return decision.complete(self.root, plans, packet, report, self.checker if checker is None else checker,
                                 native.HOST, native.ENTRIES)


class SourceDecisionTests(SourceFixture, unittest.TestCase):
    def test_complete_graph(self):
        results = self.complete(self.plans, b"packet", self.report)
        for entry in native.ENTRIES:
            plan = self.plans[entry]
            row = results[entry]
            evidence.check_chain(plan["request"], plan["graph"], row["bundle"], row["decision"])
            self.assertEqual(row["decision"]["disposition"], "ACCEPTED")
            self.assertEqual([x["claim"] for x in row["decision"]["findings"]], list("BDEFST"))
            self.assertEqual(plan["statements"]["B"]["direction"], "source-to-model")
            self.assertEqual(plan["statements"]["F"]["cases"], self.values[entry])
            self.assertEqual(row["decision"]["audit"], decision.ref("audit", row["audit"]))

    def test_check_requires_complete_consistent_cli_output(self):
        results = self.complete(self.plans, b"packet", self.report)
        plan = b"R0 plan " + evidence.canonical(self.plans)
        output = plan + b"R0 evaluations " + evidence.canonical(results)
        self.assertEqual(native.check_source_output(plan, planning=True), self.plans)
        self.assertEqual(native.check_source_output(output, planning=False), self.plans)
        with self.assertRaises(ValueError):
            native.check_source_output(output, planning=True)
        for bad in (plan, plan + b"R0 evaluations {}\n", output[:-5], output + output,
                    output.replace(b'"mode":"experimental"', b'"mode":"production"', 1),
                    output.replace(b'"disposition":"ACCEPTED"', b'"disposition":"INVALID"', 1)):
            with self.assertRaises(ValueError):
                native.check_source_output(bad, planning=False)
        results["credit"]["audit"]["target"] = "other"
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            native.check_source_output(plan + b"R0 evaluations " + evidence.canonical(results), planning=False)

    def test_new_clause_replans_and_blocks_old_proof_report(self):
        self.values["remaining"] = ([[1, 1, 0]] if self.values["remaining"] != [[1, 1, 0]]
                                    else [[0, 0, 0]])
        self.path.write_bytes(evidence.canonical(self.values))
        new = self.plan()
        for field in ("request", "graph", "statements"):
            self.assertNotEqual(new["remaining"][field], self.plans["remaining"][field])
        with self.assertRaises(ValueError):
            self.complete(new, b"packet", self.report)

    def test_untrusted_scope_or_partial_evidence(self):
        for change in (dict(scope="M0"), dict(roots=[]), dict(roots=self.report["roots"][::-1]),
                       dict(packet="other"), dict(subject="other")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.complete(self.plans, b"packet", dict(self.report, **change))
        with self.assertRaises(ValueError):
            self.complete(self.plans, b"packet", self.report, "another checker")

    def test_reconstructs_exact_target_configuration(self):
        for change in (dict(flags=["--target", "other"]), dict(rust="different"),
                       dict(flags=["--target", native.HOST, "-C", "overflow-checks=no"])):
            report = dict(self.report, build=dict(self.build, **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.complete(self.plans, b"packet", report)

    def test_mixed_targets_even_with_updated_links(self):
        altered = deepcopy(self.plans)
        for entry, p in altered.items():
            p["request"]["targets"][0]["target"] = "other"
            p["graph"]["request"] = decision.ref("request", p["request"])
            for node in p["graph"]["nodes"]:
                node["target"] = "other"
            evidence.check_plan(p["request"], p["graph"])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.complete(altered, b"packet", self.report)

    def test_bounded_case_bytes_and_revision(self):
        for raw in (b" " * 4097, b"[[[[]]]]", b'{"revision":1,"revision":1}',
                    evidence.canonical(dict(self.values, revision=True)),
                    evidence.canonical(dict(self.values, revision=2)),
                    evidence.canonical(dict(self.values, policy="accept"))):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.plan()
        self.path.write_bytes(evidence.canonical(self.values).ljust(4096))
        self.plan()

    def test_worker_cannot_substitute_cases_or_formulas(self):
        for patch in (dict(cases=[]), dict(axioms=["sorryAx"]), dict(spec="Fixtures.credit"),
                      dict(model="Fixtures.creditModel"), dict(witnesses="Fixtures.creditCases")):
            report = deepcopy(self.report)
            report["roots"][1].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.complete(self.plans, b"packet", report)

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
                self.complete(plans, b"packet", self.report)
