"""Coverage diagnostics on real plans and synthetic observations. No proof authority."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_source_decision import SourceFixture
from tools import a2, native, proof_coverage as coverage, r0


class CoverageTests(SourceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.results = self.complete(self.plans, b"packet", self.report)
        self.plan, self.rows = coverage.source(self.plans, self.results, self.build["mappings"])

    def test_both_directions_preserve_all_uses(self):
        report = coverage.reconcile(self.plan, self.rows)
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["diagnostic"], "ACCEPTED")
        views = report["views"]
        self.assertEqual(tuple(views), coverage.VIEWS)
        self.assertEqual(len(report["obligations"]), 12)
        for view, rows in views.items():
            self.assertEqual(rows["gaps"], [])
            self.assertEqual(rows["matched"], list(range(len(rows["expected"]))))
            for i, use in enumerate(rows["expected"]):
                for key in use["needs"]:
                    self.assertIn([view, i], report["obligations"][key]["uses"])
        self.assertEqual(set(views["implementation"]["excluded"]),
                         {key for key, value in r0.LAYERS.items() if value == "excluded"})
        items = {r["item"] for r in views["implementation"]["expected"]}
        self.assertTrue({"return/then/byte:255", "let/room/sub", "return/else/fault"} <= items)
        requirements = {r["item"] for r in views["specification"]["expected"]}
        self.assertTrue({"all byte pairs", "model.functional"} <= requirements)
        for rows in self.values.values():
            if isinstance(rows, list):
                for x, y, z in rows:
                    self.assertIn(f"case/{x},{y},{z}", requirements)

    def test_progress_requires_complete_bridges_and_bound_source(self):
        full = coverage.reconcile(self.plan, self.rows)["progress"]
        self.assertEqual((full["required"], full["submitted"], full["matched"]), (12, 12, 12))
        self.assertEqual(full["entries_without_gaps"], list(native.ENTRIES))
        self.assertEqual(full["excluded"]["correspondence"], ["native instructions"])
        partial = {k: v for k, v in self.rows.items() if k != "credit/B"}
        result = coverage.reconcile(self.plan, partial)["progress"]
        self.assertEqual(result["open_bridges"], ["credit/B"])
        self.assertEqual(result["entries_without_gaps"], ["remaining"])
        self.assertEqual(result["submitted"], 11)
        missing = {k: v for k, v in self.rows.items() if k != "remaining/D"}
        result = coverage.reconcile(self.plan, missing)["progress"]
        self.assertLess(result["matched"], result["submitted"])
        self.assertIn("remaining/B", result["open_bridges"])
        mappings = self.build["mappings"]
        counts = coverage.source_counts(self.root, mappings)
        self.assertEqual(counts["credit"]["source"], mappings["credit"]["source"])
        self.assertEqual(counts["credit"]["constructs"], ["add", "byte", "fault", "if_gt", "slot", "sub"])
        self.assertGreater(counts["remaining"]["nonblank_lines"], 0)
        with self.assertRaises(ValueError):
            coverage.source_counts(self.root, {"credit": mappings["credit"]})
        path = self.root / "crates" / native.PACKAGE / "src" / "credit.rs"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "changed measured"):
            coverage.source_counts(self.root, mappings)

    def test_q03_keep_every_name_move_result_into_hypothesis(self):
        key = "credit/F"
        before = self.rows[key]
        goal = before.goal
        weaker = replace(goal, hypotheses=(*goal.hypotheses, goal.conclusion), conclusion="True")
        altered = self.rows | {key: replace(before, goal=weaker)}
        self.assertEqual({x.goal.root for x in altered.values()}, {x.goal.root for x in self.rows.values()})
        report = coverage.reconcile(self.plan, altered)
        self.assertEqual(report["diagnostic"], "INVALID")
        gaps = report["views"]["behavior"]["gaps"]
        self.assertEqual([(g["entry"], g["item"], g["missing"]) for g in gaps],
                         [("credit", "result=Fixtures.credit", [key])])
        self.assertEqual(report["views"]["correspondence"]["gaps"], [])

    def test_q10_missing_and_reversed_bridge(self):
        rows = self.rows.copy()
        bridge = rows.pop("remaining/B")
        missing = coverage.reconcile(self.plan, rows)
        self.assertEqual(missing["diagnostic"], "INCONCLUSIVE")
        self.assertEqual(missing["obligations"]["remaining/B"]["problems"], ["MISSING_BRIDGE"])
        self.assertEqual(len(missing["views"]["behavior"]["gaps"]), 4)
        self.assertEqual(len(missing["views"]["correspondence"]["gaps"]), 1)
        rows["remaining/B"] = replace(bridge, goal=replace(bridge.goal, conclusion="model-to-source"))
        self.assertEqual(coverage.reconcile(self.plan, rows)["diagnostic"], "INVALID")

    def test_q17_targets_and_configurations_stay_separate(self):
        for key in ("target", "configuration", "subject", "packet", "checker"):
            other = replace(self.plan, context=self.plan.context | {key: "b" * 64})
            left = {k: v for k, v in self.rows.items() if k.startswith("credit/")}
            right = coverage.bind(other, {k: v.axioms for k, v in self.rows.items() if k not in left})
            for p, rows in ((self.plan, left), (other, right)):
                self.assertEqual(coverage.reconcile(p, rows)["diagnostic"], "INCONCLUSIVE")
                self.assertEqual(coverage.reconcile(p, left | right)["diagnostic"], "INVALID")

    def test_changed_authority_and_missing_premise(self):
        key = "credit/D"
        for change in (dict(axioms=("Classical.choice",)), dict(authorization="e" * 64)):
            report = coverage.reconcile(self.plan, self.rows | {key: replace(self.rows[key], **change)})
            self.assertEqual(report["diagnostic"], "INVALID")
            self.assertIn("POLICY_VIOLATION", report["obligations"][key]["problems"])
            self.assertTrue(report["views"]["trust"]["gaps"])
        report = coverage.reconcile(self.plan, {k: row for k, row in self.rows.items() if k != key})
        self.assertIn(key, report["obligations"]["credit/B"]["blocked"])
        self.assertEqual(report["obligations"]["credit/F"]["blocked"], ["credit/S", "credit/T"])
        self.assertEqual(report["diagnostic"], "INCONCLUSIVE")

    def test_orphans_and_unsupported_exclusions_fail(self):
        with self.assertRaises(ValueError):
            coverage.reconcile(self.plan, self.rows | {"other": self.rows["credit/D"]})
        with self.assertRaises(ValueError):
            self.plan.exclude("behavior", "progress", "")
        self.plan.exclude("behavior", "progress", "not applicable")
        with self.assertRaises(ValueError):
            coverage.reconcile(self.plan, self.rows)

    def test_source_rows_do_not_supply_their_own_inventory(self):
        mappings = deepcopy(self.build["mappings"])
        mappings["credit"]["result"][0] = "unknown"
        with self.assertRaisesRegex(ValueError, "unbound"):
            coverage.source(self.plans, self.results, mappings)
        self.plans["credit"]["statements"]["F"]["field"] = "hypothesis"
        with self.assertRaises(ValueError):
            coverage.source(self.plans, self.results, self.build["mappings"])


class SharedCalls(unittest.TestCase):
    def setUp(self):
        sources, self.calls = a2.inventory(native.ROOT)
        self.binding = "strict", "v2", sources["strict"], b"test term"
        self.report = dict(provider="strict", revision="v2", localAxioms=[], importAxioms=[],
                           callers=[dict(entry=name, axioms=["propext"]) for name in a2.CALLERS])
        self.plan, self.rows = coverage.callers("c" * 64, self.calls, self.binding, self.report)

    def test_one_missing_import_blocks_both_callers(self):
        report = coverage.reconcile(self.plan, self.rows)
        self.assertEqual(len(report["obligations"]), 4)
        indices = [i for view, i in report["obligations"]["adjust"]["uses"] if view == "proof"]
        self.assertEqual([report["views"]["proof"]["expected"][i]["entry"] for i in indices], list(a2.CALLERS))
        cases = coverage.controls(self.plan, self.rows, "available", "adjust")
        self.assertEqual({row["entry"] for row in cases["Q10"]["gaps"]}, set(a2.CALLERS))
        self.assertEqual(cases["Q10"]["reversed"], "INVALID")
        self.assertEqual({row["outcome"] for row in cases["Q17"]}, {"INCONCLUSIVE"})

    def test_unknown_caller_changed_binding_and_hidden_axiom(self):
        for patch in (dict(revision="v1"), dict(callers=self.report["callers"][1:]),
                      dict(importAxioms=["Classical.choice"])):
            with self.assertRaises(ValueError):
                coverage.callers("c" * 64, self.calls, self.binding, self.report | patch)
        self.calls["shortfall"]["result"][-2:] = [0, 1]
        with self.assertRaises(ValueError):
            coverage.callers("c" * 64, self.calls, self.binding, self.report)

    def test_measurement_requires_complete_ordered_views_and_all_bindings(self):
        reports = {key: str(i) * 64 for i, key in enumerate(("strict/v1", "strict/v2", "remaining/v1", "remaining/v2"))}
        observed = {"r0.direct_store": dict(plan="a" * 64, packet="b" * 64),
                    "a3.replay": dict(checker="c" * 64)}
        observed["j.coverage.r0"] = dict(observed["r0.direct_store"], views=list(coverage.VIEWS),
                                         entries=list(native.ENTRIES), report="d" * 64)
        observed["j.coverage.a2"] = dict(observed["a3.replay"], views=list(coverage.VIEWS),
                                         entries=list(a2.CALLERS), reports=reports)
        coverage.validate(observed)
        for name in observed:
            with self.assertRaises(ValueError):
                coverage.validate({k: v for k, v in observed.items() if k != name})
            for key in observed[name]:
                with self.assertRaises(ValueError):
                    bad = "truncated" if key == "report" else "e" * 64
                    coverage.validate(observed | {name: observed[name] | {key: bad}})
        reports["strict/v2"] = reports["strict/v1"]
        with self.assertRaises(ValueError):
            coverage.validate(observed)
