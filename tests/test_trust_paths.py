"""R0 historical paths, per-use changes and private replay controls."""

from copy import deepcopy
from hashlib import sha256
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_source_decision import SourceFixture
from tools import evidence, native, trust, trust_path_checks as checks, trust_paths as paths
from tools import verification as api, verify

canonical = evidence.canonical


class TrustHistory(SourceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.plan_path = self.root / "plan.json"
        self.path = self.root / "replay.json"
        self.before = self.root / "before.json"
        self.after = self.root / "after.json"
        planned = dict(format=api.FORMAT, operation="plan", plans=self.plans)
        self.plan_path.write_bytes(canonical(planned))
        self.snapshot = dict(planned, operation="replay", evaluations=self.complete(self.plans, b"packet", self.report))
        self.path.write_bytes(canonical(self.snapshot))
        self.policy = dict(format=trust.FORMAT, plan=api._plan_id(self.plans), checker=self.checker,
                           epoch=1, valid_from=10, expires=20, revoked=[])
        self.before.write_bytes(canonical(self.policy))
        self.after.write_bytes(canonical(dict(self.policy, epoch=2, revoked=[self.checker])))

    def test_shared_premise_and_both_alternatives_in_a_diamond(self):
        report = api.explain(self.path)
        graph = report["trust_paths"]
        self.assertEqual(graph["facts"]["policy"]["state"], "open")
        for entry in native.ENTRIES:
            uses = graph["uses"][entry]
            for labels in (["F", "S", "D", "host"], ["F", "T", "D", "host"]):
                self.assertIn(dict(fact="assumption/host", path=labels), uses)
            self.assertIn(dict(fact="axiom/propext", path=["axioms", "propext"]), uses)
            self.assertIn(dict(fact="assumption/frontend", path=["B", "frontend"]), uses)
        self.assertIn("credit → F → S → D → host", verify.human(report))
        self.assertEqual(graph["facts"]["credit/B"]["state"], "discharged")
        self.assertEqual(graph["facts"]["assumption/host"]["state"], "assumed")

    def test_plan_is_open_and_empty_audit_is_distinct(self):
        report = deepcopy(self.report)
        report["roots"][0]["axioms"] = []
        self.path.write_bytes(canonical(dict(self.snapshot, evaluations=self.complete(self.plans, b"packet", report))))
        before = api.explain(self.plan_path)["trust_paths"]["facts"]
        after = api.explain(self.path)["trust_paths"]["facts"]
        for name in ("assumption/host", "credit/D", "credit/axioms", "packet", "checker"):
            self.assertEqual(before[name]["state"], "open")
        self.assertIsNone(before["credit/axioms"]["meaning"])
        self.assertEqual(after["credit/axioms"], dict(meaning=[], state="recorded", edges=[]))
        self.assertEqual(after["remaining/axioms"]["meaning"], ["propext"])
        self.assertEqual(api.diff(self.plan_path, self.path)["entries"]["credit"]["change_kind"], "recording")

    def test_same_assumption_identifier_different_definition(self):
        assumptions = dict(evidence.REGISTRY["assumptions"], host="Require a second checking host")
        registry = dict(evidence.REGISTRY, assumptions=assumptions)
        (self.root / "contracts/claims.json").write_bytes(canonical(registry))
        with patch.object(evidence, "REGISTRY", registry):
            plans = self.plan()
            results = self.complete(plans, b"packet", self.report)
        revised = self.root / "revised.json"
        revised.write_bytes(canonical(dict(self.snapshot, plans=plans, evaluations=results)))
        change = api.diff(self.path, revised)["trust_paths"]
        host = change["changes"]["assumption/host"]
        self.assertEqual(host["reasons"], ["meaning"])
        self.assertEqual(host["after"]["meaning"], assumptions["host"])
        for side in ("before", "after"):
            self.assertEqual(set(change[side]), set(native.ENTRIES))
            for uses in change[side].values():
                self.assertIn(dict(fact="assumption/host", path=["F", "T", "D", "host"]), uses)

    def test_inspection_never_activates_or_uses_policy(self):
        saved = self.path.read_bytes()
        with (patch.object(trust, "current") as current, patch.object(trust, "activate") as activate,
              patch.object(native, "check") as replay, patch.object(trust, "check_time") as clock):
            info = api.explain(self.path, policy=self.after)
            changes = api.diff(self.path, self.path, before_policy=self.before, after_policy=self.after)
            for op in (current, activate, replay, clock):
                op.assert_not_called()
        self.assertEqual(info["trust_paths"]["facts"]["checker"]["state"], "revoked")
        self.assertTrue(changes["diagnostic_only"])
        self.assertIn("revoked", verify.human(changes))
        self.assertEqual(changes["trust_paths"]["changes"]["checker"]["reasons"], ["state"])
        for row in changes["entries"].values():
            self.assertEqual(row["change_kind"], "review_required")
            self.assertTrue(row["policy_changed"])
            self.assertFalse(row["evidence_changed"])
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertNotIn("disposition", changes)

    def test_expiry_epoch_and_plan_or_packet_withdrawal(self):
        for edit in (dict(expires=21), dict(epoch=2), dict(revoked=[self.policy["plan"]]),
                     dict(revoked=[self.report["packet"]])):
            self.after.write_bytes(canonical(self.policy | edit))
            change = api.diff(self.path, self.path, before_policy=self.before, after_policy=self.after)
            self.assertTrue(all(v["policy_changed"] for v in change["entries"].values()))
            self.assertEqual(change["trust_paths"]["changes"]["policy"]["before"]["meaning"]["expires"], 20)
        self.assertEqual(change["trust_paths"]["changes"]["packet"]["after"]["state"], "revoked")

    def test_unchanged_policy_can_revoke_a_different_proof(self):
        alternate = deepcopy(self.report)
        alternate["packet"] = sha256(b"alternate proof").hexdigest()
        self.after.write_bytes(canonical(self.policy | dict(revoked=[alternate["packet"]])))
        revised = self.root / "revised.json"
        replay = self.complete(self.plans, b"alternate proof", alternate)
        revised.write_bytes(canonical(dict(self.snapshot, evaluations=replay)))
        change = api.diff(self.path, revised, before_policy=self.after, after_policy=self.after)
        self.assertTrue(all(r["change_kind"] == "review_required" and not r["policy_changed"]
                            for r in change["entries"].values()))

    def test_mismatched_policy_cannot_supply_trust(self):
        for key, reason in (("plan", "PLAN_MISMATCH"), ("checker", "CHECKER_MISMATCH")):
            self.after.write_bytes(canonical(self.policy | {key: "0" * 64}))
            error, code = verify.execute("explain", path=self.path, policy=self.after)
            self.assertEqual((code, error["reason"]), (2, reason))
        with self.assertRaises(ValueError):
            api.diff(self.path, self.path, before_policy=self.before)
        self.after.write_bytes(canonical(self.policy | {"expires": 10}))
        with self.assertRaises(ValueError):
            api.explain(self.path, policy=self.after)
        self.after.write_bytes(canonical(self.policy | {"revoked": [self.checker, self.checker]}))
        with self.assertRaises(ValueError):
            api.explain(self.path, policy=self.after)

    def test_policies_require_r0_even_when_both_formats_are_missing(self):
        for report in ({}, {"format": api.MATRIX_FORMAT}):
            self.path.write_bytes(canonical(report))
            with self.assertRaisesRegex(ValueError, "policies require R0 snapshots"):
                api.explain(self.path, policy=self.before)
            with self.assertRaisesRegex(ValueError, "policies require R0 snapshots"):
                api.diff(self.path, self.path, before_policy=self.before, after_policy=self.after)

    def test_cold_cli_without_experiment_modules(self):
        cold = self.root / "cold"
        native.copy_inputs(cold, native.CONSUMER_INPUTS)
        self.assertFalse((cold / "tools/trust_path_checks.py").exists())
        self.assertTrue({"tools/trust_paths.py", "tools/incremental.py"} <= set(native.SOURCE_CHECKER))
        for args, result in [
            (["explain", self.path, "--policy", self.after], api.explain(self.path, policy=self.after)),
            (["diff", self.path, self.path, "--before-policy", self.before, "--after-policy", self.after],
             api.diff(self.path, self.path, before_policy=self.before, after_policy=self.after)),
        ]:
            cmd = [sys.executable, "-I", "-B", "tools/verify.py", *args]
            self.assertEqual(subprocess.check_output([*cmd, "--json"], cwd=cold), canonical(result))
            self.assertEqual(subprocess.check_output(cmd, cwd=cold).decode(), verify.human(result) + "\n")


class SelectiveTrust(unittest.TestCase):
    @staticmethod
    def run_selected(selected, derive):
        return [dict(entry=k, root="Replay." + k, spec="Fixtures." + k, axioms=["propext"],
                     boundAxioms=[] if k in derive else None) for k in selected]

    def test_removed_use_and_new_replacement_dependency(self):
        def graph(derive):
            return paths.describe(checks.dependencies("c", "p", derive, 256, None), checks.ROOTS)
        old, revised = graph(()), graph(("credit",))
        delta = paths.compare(old, revised)
        for side in ("before", "after"):
            self.assertEqual(set(delta[side]), {"credit"})
        self.assertIn(dict(fact="range", path=["bound"]), delta["before"]["credit"])
        self.assertIn(dict(fact="derived/credit", path=["bound"]), delta["after"]["credit"])
        self.assertIn(dict(fact="range", path=["bound"]), old["uses"]["credit"])
        self.assertNotIn(dict(fact="range", path=["bound"]), revised["uses"]["credit"])
        self.assertIn(dict(fact="range", path=["bound"]), revised["uses"]["remaining"])
        self.assertIn(dict(fact="kernel", path=["bound", "result", "checker"]), revised["uses"]["credit"])
        removed = paths.compare(revised, graph(checks.ROOTS))
        self.assertEqual(removed["changes"]["range"]["reasons"], ["removed"])
        self.assertEqual(set(removed["before"]), {"remaining"})

    def test_order_of_uses_is_part_of_the_comparison(self):
        def graph(order):
            return paths.describe({"root": paths.fact("both", "required", ((k, "shared") for k in order)),
                                   "shared": paths.fact("premise", "assumed")}, ("root",))
        delta = paths.compare(graph(("a", "b")), graph(("b", "a")))
        self.assertEqual(delta["changes"]["root"]["reasons"], ["edges"])

    def test_selective_and_clean_paths_and_exact_measures(self):
        steps = checks.compare("c" * 64, "d" * 64, self.run_selected)
        self.assertEqual(steps["discharge"]["work"]["rechecked"], ["credit"])
        self.assertEqual(steps["weaken"]["reasons"], {"credit": [], "remaining": ["open"]})
        self.assertEqual(steps["withdraw"]["work"]["refused"], ["remaining"])
        self.assertEqual(steps["shared"]["work"]["refused"], list(checks.ROOTS))
        row = dict(packet="d" * 64, checker="c" * 64, steps=steps)
        sample = {"m0.cold": dict(packet="d" * 64), "q14.trust_paths": row}
        checks.validate(sample)
        for field in ("reasons", "work"):
            changed = deepcopy(sample)
            changed["q14.trust_paths"]["steps"]["withdraw"][field] = {}
            with self.assertRaises(ValueError):
                checks.validate(changed)
        row["packet"] = "e" * 64
        with self.assertRaises(ValueError):
            checks.validate(sample)

    def test_no_missing_or_unsolicited_discharge(self):
        for expected in ((), ("credit",)):
            for change in (dict(boundAxioms=None if expected else []), dict(axioms=["Classical.choice"]),
                           dict(spec="Fixtures.remaining")):
                rows = self.run_selected(("credit",), expected)
                rows[0].update(change)
                with self.assertRaises(ValueError):
                    checks.verify_rows(rows, ("credit",), expected)

    def test_incomplete_cyclic_and_excessive_graphs(self):
        with self.assertRaises(ValueError):
            paths.describe({"root": paths.fact("x", "open", (("a", "missing"),))}, ("root",))
        with self.assertRaises(ValueError):
            paths.describe({"root": paths.fact("x", "open", (("a", "root"),))}, ("root",))
        with patch.object(paths, "MAX_USES", 1), self.assertRaises(ValueError):
            paths.describe(checks.dependencies("c", "p", (), 256, None), checks.ROOTS)
