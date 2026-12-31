"""S3.1 transport and failure boundaries. CI separately replays the real packet."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_source_decision import SourceFixture
from tools import evidence, native, r0, source_decision, verification as api, verify

CLI = [sys.executable, "-I", "-B", str(native.ROOT / "tools/verify.py")]


class InterfaceTests(SourceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.packet = self.root / "input.json"
        data = b'{"format":"m0-proof-terms/1","terms":[]}'
        self.packet.write_bytes(data)
        self.report["packet"] = sha256(data).hexdigest()
        self.results = self.complete(self.plans, data, self.report)
        self.plan_path = self.root / "plan.json"
        self.replay_path = self.root / "replay.json"
        with patch.object(api, "_platform"), patch.object(native, "check") as driver:
            driver.return_value = self.plans, None
            self.planned = api.plan()
            driver.assert_called_once_with("plan-source", diagnostics=False)
            driver.return_value = self.plans, self.results
            self.checked = api.replay(self.packet)
            driver.assert_called_with("verify-source", packet_path=self.packet, expected_plans=None, diagnostics=False)
        self.plan_path.write_bytes(evidence.canonical(self.planned))
        self.replay_path.write_bytes(evidence.canonical(self.checked))

    def run_cli(self, *args, code=0):
        result = subprocess.run([*CLI, *args], cwd=self.root, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_explain_and_diff_use_the_same_api_without_replay(self):
        for op, paths in (("explain", [self.replay_path]), ("explain", [self.plan_path]),
                          ("diff", [self.plan_path, self.replay_path])):
            with self.subTest(op=op), patch.object(native, "check") as checker:
                report = getattr(api, op)(*paths)
                checker.assert_not_called()
                self.assertEqual(self.run_cli(op, *paths, "--json"), evidence.canonical(report))
                self.assertEqual(self.run_cli(op, *paths).decode(), verify.human(report) + "\n")
                self.assertNotIn("disposition", report)
        change = api.diff(self.plan_path, self.replay_path)["entries"]["remaining"]
        self.assertTrue(change["evidence_changed"])
        self.assertEqual(change["invalidated"], [])
        claims = api.explain(self.replay_path)["entries"]["remaining"]["claims"]
        self.assertEqual([row["claim"] for row in claims], list("BDEFST"))
        self.assertEqual(claims[0]["requires"], ["D", "T"])

    def write_revision(self, *, packet=None, axioms=None, assumptions=None, subject=None, checker=None):
        """Rebuild every link so the two snapshots are individually consistent."""
        data = packet if packet is not None else self.packet.read_bytes()
        report = deepcopy(self.report)
        report.update(packet=sha256(data).hexdigest(), subject=subject or self.subject)
        if axioms is not None:
            report["roots"][0]["axioms"] = axioms
        registry = dict(evidence.REGISTRY, assumptions=assumptions or evidence.REGISTRY["assumptions"])
        (self.root / "contracts/claims.json").write_bytes(evidence.canonical(registry))
        with (patch.object(evidence, "REGISTRY", registry), patch.object(self, "subject", report["subject"]),
              patch.object(self, "checker", checker or self.checker)):
            plans = self.plan()
            results = self.complete(plans, data, report)
        path = self.root / "revision.json"
        path.write_bytes(evidence.canonical(dict(self.checked, plans=plans, evaluations=results)))
        return path

    def test_review_binds_the_root_scope_and_each_statement(self):
        for path in (self.plan_path, self.replay_path):
            report = api.explain(path)
            self.assertTrue(report["diagnostic_only"])
            for entry, item in report["entries"].items():
                plan = self.plans[entry]
                scope = item["guarantee"]
                self.assertEqual(scope["target"], native.HOST)
                self.assertEqual(scope["root"], plan["statements"]["F"]["root"])
                self.assertEqual(scope["spec"], f"Fixtures.{entry}")
                self.assertEqual(scope["direction"], "source-to-model")
                self.assertEqual(scope["domain"], [[0, 255], [0, 255]])
                self.assertEqual(scope["layers"], r0.LAYERS)
                self.assertEqual(scope["request"], plan["graph"]["request"])
                self.assertEqual(scope["witnesses"], plan["statements"]["F"]["witnesses"])
                self.assertEqual([row["statement"] for row in item["claims"]],
                                 [node["statement"] for node in plan["graph"]["nodes"]])
                self.assertEqual("root" in item, path == self.replay_path)
                self.assertEqual("assumptions" in item, path == self.replay_path)
            human = verify.human(report)
            for phrase in ("min(255, used + amount)", "max(0, balance - debit)", "No fresh replay",
                           "L6", "L10", "Replay.creditBridge", "Replay.remainingBridge"):
                self.assertIn(phrase, human)

    def test_proof_changes_do_not_imply_a_different_guarantee(self):
        path = self.write_revision(packet=b"alternate proof structure")
        for other, kind in ((self.replay_path, "unchanged"), (self.plan_path, "recording"),
                            (path, "evidence_only")):
            diff = api.diff(self.replay_path, other)
            self.assertTrue(diff["diagnostic_only"])
            for row in diff["entries"].values():
                self.assertEqual(row["change_kind"], kind)
                self.assertEqual(row["scope_changes"], {})
                self.assertEqual(row["invalidated"], [])
                self.assertEqual(row["assumption_changes"], None if kind == "recording" else {})
                self.assertEqual(row["axiom_changes"], None if kind == "recording" else {})
                self.assertEqual(row["implication"], "unproved")

    def test_axioms_are_scoped_to_the_recorded_root_in_both_directions(self):
        other = self.write_revision(axioms=[])
        for a, b, added in ((other, self.replay_path, True), (self.replay_path, other, False)):
            changes = api.diff(a, b)["entries"]
            self.assertEqual(changes["credit"]["change_kind"], "review_required")
            self.assertEqual(changes["credit"]["axiom_changes"],
                             dict(added=["propext"] if added else [], removed=[] if added else ["propext"]))
            self.assertEqual(changes["remaining"]["change_kind"], "unchanged")
            self.assertEqual(changes["remaining"]["axiom_changes"], {})

    def test_same_root_with_changed_trust_requires_review(self):
        old = evidence.REGISTRY["assumptions"]
        new = dict(old, frontend="Additional parser premise", host="Changed host premise")
        revised = self.write_revision(assumptions=new)
        comparison = api.diff(self.replay_path, revised)
        for entry, row in comparison["entries"].items():
            self.assertEqual(row["change_kind"], "review_required")
            self.assertEqual(row["root"], f"Replay.{entry}Bridge")
            self.assertEqual(row["changed_assumptions"], ["frontend", "host"])
            self.assertEqual(row["assumption_changes"]["frontend"],
                             dict(before=old["frontend"], after=new["frontend"], claims=["B"]))
            self.assertEqual(row["assumption_changes"]["host"]["claims"], list("BDEFST"))
            self.assertIn("policy", row["scope_changes"])
            self.assertEqual(row["implication"], "unproved")
        self.assertIn("Additional parser premise", verify.human(comparison))

    def test_scope_before_evidence_and_no_silent_domain_restriction(self):
        path = self.write_revision(subject="1" * 64, checker="2" * 64)
        report = api.diff(self.replay_path, path)
        for row in report["entries"].values():
            self.assertEqual(row["change_kind"], "review_required")
            self.assertEqual(set(row["scope_changes"]), {"semantics", "trust"})
            self.assertEqual(row["invalidated"], list("BDEFST"))
        human = verify.human(report)
        self.assertLess(human.index("semantics"), human.index("evidence changed"))
        # R0 admits only the full byte square. Neither an unknown domain
        # field nor a different target can silently become comparable.
        for field, value in (("domain", [[0, 254], [0, 255]]), ("profile", "M0")):
            bad = deepcopy(self.planned)
            bad["plans"]["credit"]["request"][field] = value
            path.write_bytes(evidence.canonical(bad))
            self.run_cli("diff", self.plan_path, path, "--json", code=2)

    def test_witness_edit_preserves_cases_and_domain(self):
        path = self.root / "contracts/arithmetic-v1.json"
        contract = json.loads(path.read_bytes())
        old = contract["models"]["credit"]["witnesses"]["then"]
        new = [255, 1, 255] if old != [255, 1, 255] else [254, 2, 255]
        contract["models"]["credit"]["witnesses"]["then"] = new
        path.write_bytes(evidence.canonical(contract))
        revised = self.write_revision()
        entries = api.diff(self.replay_path, revised)["entries"]
        self.assertEqual(entries["remaining"]["change_kind"], "unchanged")
        row = entries["credit"]
        self.assertEqual(row["change_kind"], "review_required")
        self.assertEqual(row["changed"], ["contract", "model"])
        self.assertEqual(row["witness_changes"], {"then": dict(before=old, after=new)})
        self.assertEqual((row["added"], row["removed"]), ([], []))
        self.assertEqual(api.explain(revised)["entries"]["credit"]["guarantee"]["domain"],
                         [[0, 255], [0, 255]])

    def test_historical_premises_come_from_the_report(self):
        narrowed = dict(evidence.REGISTRY["assumptions"], model="Only sums below 256")
        revised = self.write_revision(assumptions=narrowed)
        prior = api.explain(revised)["entries"]["credit"]
        self.assertEqual(prior["assumptions"], narrowed)
        change = api.diff(self.replay_path, revised)["entries"]["credit"]
        self.assertEqual(change["change_kind"], "review_required")
        self.assertEqual(change["assumption_changes"]["model"]["after"], narrowed["model"])
        self.assertEqual(change["assumption_changes"]["model"]["claims"], list("BDEFST"))
        self.assertEqual(change["root"], prior["guarantee"]["root"])
        self.assertIsNone(api.diff(self.plan_path, revised)["entries"]["credit"]["assumption_changes"])
        self.assertIn(b"Only sums below 256", self.run_cli("diff", self.replay_path, revised))
        self.assertEqual(api.diff(self.plan_path, revised)["entries"]["credit"]["change_kind"], "review_required")

    def test_contract_change_invalidates_request(self):
        self.values["remaining"] = [[1, 1, 0]] if self.values["remaining"] != [[1, 1, 0]] else [[0, 0, 0]]
        self.path.write_bytes(evidence.canonical(self.values))
        self.plan_path.write_bytes(evidence.canonical(dict(self.planned, plans=self.plan())))
        row = api.diff(self.replay_path, self.plan_path)["entries"]["remaining"]
        self.assertIn("contract", row["changed"])
        self.assertEqual(row["added"], self.values["remaining"])
        self.assertEqual(row["invalidated"], list("BDEFST"))

    def test_expected_plan_is_a_constraint_only(self):
        with patch.object(api, "_platform"), patch.object(native, "check") as driver:
            with self.assertRaisesRegex(ValueError, "planning snapshot"):
                api.replay(self.packet, expected_plan=self.replay_path)
            driver.assert_not_called()
            driver.return_value = self.plans, self.results
            self.assertEqual(api.replay(self.packet, expected_plan=self.plan_path), self.checked)
            self.assertEqual(driver.call_args.kwargs["expected_plans"], evidence.canonical(self.plans))
            self.values["remaining"] = [[1, 1, 0]]
            self.path.write_bytes(evidence.canonical(self.values))
            self.plan_path.write_bytes(evidence.canonical(dict(self.planned, plans=self.plan())))
            for operation in ("replay", "qualify"):
                error, code = verify.execute(operation, packet=self.packet, expected_plan=self.plan_path)
                self.assertEqual((code, error["reason"]), (2, "PLAN_MISMATCH"))
                self.assertNotIn("evaluations", error)

    def test_stale_plan_stops_before_proof_worker(self):
        def compiler(args, **kwargs):
            if args[-1] == "-vV":
                return f"host: {native.HOST}".encode()
            args[-1].write_bytes(b"metadata")

        with (patch.object(api, "_platform"), patch.object(native, "rust_tools", return_value=self.root),
              patch.object(native, "check_version"), patch.object(native, "extract_lean") as extract,
              patch.object(native, "run_tool", side_effect=compiler), patch.object(native, "proof_commands") as worker):
            current = api.plan()
            self.assertNotEqual(current["plans"], self.plans)
            with self.assertRaises(native.PlanMismatch):
                api.replay(self.packet, expected_plan=self.plan_path)
            worker.assert_not_called()
            extract.assert_not_called()

    def test_malformed_branch_witnesses_even_with_consistent_links(self):
        path = self.root / "contracts/arithmetic-v1.json"
        contract = json.loads(path.read_bytes())
        for witnesses in ({"then": [0, 0, 0]}, {"then": [0, 0, 0], "else": [1, 2, True]}):
            contract["models"]["credit"]["witnesses"] = witnesses
            path.write_bytes(evidence.canonical(contract))
            with self.assertRaises(ValueError):
                self.plan()
            with patch.object(source_decision, "check_witnesses"):
                forged = dict(self.planned, plans=self.plan())
            self.plan_path.write_bytes(evidence.canonical(forged))
            with self.assertRaises(ValueError):
                api.inspect_snapshot(self.plan_path)

    def test_relinked_invalid_audit_identities(self):
        for field in ("subject", "checker"):
            with self.subTest(field=field), patch.object(self, field, "bogus"):
                plans = self.plan()
                report = dict(self.report, subject=self.subject)
                results = self.complete(plans, self.packet.read_bytes(), report)
                with self.assertRaisesRegex(ValueError, f"wrong {field} identity"):
                    api.validate_snapshot(dict(self.checked, plans=plans, evaluations=results))

    def test_unknown_status_partial_scope_and_wrong_statement(self):
        for mutation in ("status", "partial", "extra", "audit", "statement", "role", "revision"):
            case = deepcopy(self.checked)
            row = case["evaluations"]["credit"]
            if mutation == "status":
                row["decision"]["disposition"] = "PASS"
            elif mutation == "partial":
                del case["evaluations"]["remaining"]
            elif mutation == "extra":
                case["deploy"] = True
            elif mutation == "audit":
                row["audit"]["checker"] = "other"
            elif mutation == "statement":
                case["plans"]["credit"]["statements"]["B"]["direction"] = "model-to-source"
            elif mutation == "role":
                case["operation"] = "plan"
            else:
                case["format"] = "linura-verify.local/v2"
            self.replay_path.write_bytes(evidence.canonical(case))
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                api.inspect_snapshot(self.replay_path)

    def test_relinked_audit_cannot_remove_or_replace_assumptions(self):
        for assumptions in ({}, dict(evidence.REGISTRY["assumptions"], host="different host")):
            report = deepcopy(self.checked)
            for row in report["evaluations"].values():
                row["audit"]["assumptions"] = assumptions
                row["decision"]["audit"] = evidence.reference("audit", evidence.canonical(row["audit"]))
            self.replay_path.write_bytes(evidence.canonical(report))
            with self.assertRaises(ValueError):
                api.explain(self.replay_path)

    def test_live_unknown_or_partial_result_never_returns_success(self):
        for changed in ("bad", "missing", "labels_only", "missing_proof", "unknown_format"):
            report = deepcopy(self.checked)
            if changed == "bad":
                report["evaluations"]["remaining"]["decision"]["disposition"] = "PASS"
            elif changed == "missing":
                report["evaluations"].pop("remaining")
            elif changed == "labels_only":
                report = dict(operation="replay", evaluations={
                    k: dict(decision=dict(disposition="ACCEPTED")) for k in native.ENTRIES})
            elif changed == "missing_proof":
                report["evaluations"]["remaining"]["bundle"]["submissions"][0]["candidates"].clear()
            else:
                report["format"] = "unknown"
            with patch.object(api, "replay", return_value=report):
                error, status = verify.execute("replay")
                self.assertEqual(status, 2)
                self.assertNotIn("evaluations", error)
        with patch.object(api, "plan", return_value=dict(operation="plan")):
            self.assertEqual(verify.execute("plan")[1], 2)

    def test_error_kind_cannot_claim_a_decision(self):
        for kind in ("ACCEPTED", "REFUTED", "UNKNOWN"):
            with self.subTest(kind=kind), patch.object(api, "replay", side_effect=r0.SourceError("x", 0, kind=kind)):
                error, code = verify.execute("replay")
                self.assertEqual(code, 1)
                self.assertEqual(error["reason"], "CHECK_FAILED_OR_INTERRUPTED")
                self.assertNotIn(kind, verify.human(error))

    def test_unsupported_source_reports_file_and_rule(self):
        unit = self.root / "crates" / native.PACKAGE / "src/credit.rs"
        changed = unit.read_bytes().replace(b"used + amount", b"helper(used)")
        unit.write_bytes(changed)
        with patch.object(api, "plan", side_effect=lambda: native.check_units(self.root, None, "test")):
            error, code = verify.execute("plan")
        self.assertEqual(code, 4)
        self.assertEqual(error["entry"], "credit")
        self.assertEqual(error["offset"], changed.index(b"helper"))
        self.assertIn("function calls", error["detail"])
        self.assertIn("credit.rs", verify.human(error))

    def test_ambiguous_paths_fail_before_reading_any_input(self):
        for op in ("replay", "qualify"):
            for flag in ("--packet", "--expect-plan"):
                with self.subTest(op=op, flag=flag):
                    self.assertEqual(self.run_cli(op, flag, "first", flag + "=last", "--json", code=2), b"")

    @unittest.skipUnless(os.name == "posix", "requires symlinks")
    def test_symlink_loop_is_an_input_error(self):
        loop = self.root / "loop"
        loop.symlink_to(loop)
        for args in (("explain", loop), ("replay", "--packet", loop), ("qualify", "--expect-plan", loop)):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args, "--json", code=2), evidence.canonical(
                    dict(format=api.FORMAT, operation="error", reason="INVALID_INPUT_OR_EVIDENCE")))

    def test_snapshot_framing(self):
        raw = self.replay_path.read_bytes()
        for data in (raw[:-1], raw + raw, raw + b"\n", raw.replace(b"{", b'{"format":"other",', 1),
                     b"[]\n", b"{}\n", b" " * (evidence.MAX_RECORD + 1), b"[" * 17 + b"]" * 17 + b"\n"):
            self.replay_path.write_bytes(data)
            with self.assertRaises(ValueError):
                api.inspect_snapshot(self.replay_path)

    def test_saved_result_is_never_a_proof_packet(self):
        with patch.object(api, "_platform"), patch.object(native, "check") as driver:
            for path in (self.replay_path, self.plan_path):
                report, status = verify.execute("replay", packet=path)
                self.assertEqual(status, 2)
                self.assertEqual(report["operation"], "error")
            driver.assert_not_called()

    def test_explicit_packet_never_uses_or_replaces_saved_bytes(self):
        saved = self.root / "saved.json"
        saved.write_bytes(b"unchanged")
        with (patch.object(native, "PACKET", saved),
              patch.object(native, "lean_phase", return_value=self.report) as worker):
            native.proof_commands("lean", self.root, self.root, "verify-source",
                                  build=self.build, packet_path=self.packet)
            worker.assert_called_once()
            self.assertEqual(worker.call_args.kwargs["packet"], self.packet.read_bytes())
            self.assertEqual(saved.read_bytes(), b"unchanged")
            self.packet.unlink()
            with self.assertRaises(native.MissingPrerequisite):
                native.proof_commands("lean", self.root, self.root, "verify-source",
                                      build=self.build, packet_path=self.packet)
            worker.assert_called_once()

    def test_packet_substitution_fails(self):
        self.packet.write_bytes(b'{"format":"m0-proof-terms/1","terms":[[]]}')
        with patch.object(api, "_platform"), patch.object(native, "check", return_value=(self.plans, self.results)):
            with self.assertRaisesRegex(ValueError, "changed proof packet"):
                api.replay(self.packet)

    def test_exit_codes_and_interruptions(self):
        for exc, expected in ((KeyboardInterrupt(), 1), (subprocess.TimeoutExpired([], 1), 5),
                              (subprocess.CalledProcessError(1, []), 1), (ValueError(), 2),
                              (FileNotFoundError(), 5), (r0.SourceError("call", 12, kind="UNSUPPORTED"), 4)):
            with self.subTest(exc=exc), patch.object(api, "replay", side_effect=exc):
                report, code = verify.execute("replay")
                self.assertEqual(code, expected)
                self.assertEqual(report["operation"], "error")
                self.assertNotIn("ACCEPTED", verify.human(report))
        self.assertEqual(report["offset"], 12)
        self.assertEqual(api.STATUS, dict(ACCEPTED=0, INVALID=2, REFUTED=3, UNSUPPORTED=4, INCONCLUSIVE=5))

    def test_replay_does_not_qualify_release(self):
        with patch.object(api, "replay", return_value=self.checked) as replay:
            report, code = verify.execute("qualify", packet=self.packet)
            replay.assert_called_once_with(self.packet, expected_plan=None, from_store=None)
        self.assertEqual(code, 5)
        self.assertEqual(report["reason"], "NO_QUALIFIED_MATRIX")
        self.assertEqual(sum(map(len, report["pending_cases"].values())), 21)
        self.assertEqual(len(report["pending_gates"]), 7)
        self.assertEqual(report["pending_gates"], list(api.repository.RELEASE_GATES))
        self.assertNotIn("ACCEPTED", verify.human(report))

    def test_qualify_withholds_report_if_a_gate_is_substituted(self):
        native.copy_inputs(self.root, ("ARCHITECTURE.md", "ROADMAP.md", "docs/qualification.md"))
        path = self.root / "docs/qualification.md"
        text = path.read_text(encoding="utf-8").replace("| Recovery |", "| Coverage |")
        path.write_text(text, encoding="utf-8")
        with patch.object(native, "ROOT", self.root), patch.object(api, "replay", return_value=self.checked):
            report, code = verify.execute("qualify", packet=self.packet)
        self.assertEqual(code, 2)
        self.assertEqual(report, dict(format=api.FORMAT, operation="error", reason="INVALID_INPUT_OR_EVIDENCE"))

    @unittest.skipUnless(os.name == "posix", "pipe check requires POSIX")
    def test_broken_output_cannot_pass(self):
        read, write = os.pipe()
        os.close(read)
        try:
            run = subprocess.run([*CLI, "explain", self.plan_path, "--json"], stdout=write, timeout=15)
        finally:
            os.close(write)
        self.assertEqual(run.returncode, 1)
