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
              patch.object(native, "check_version"), patch.object(native, "extract_lean"),
              patch.object(native, "run_tool", side_effect=compiler), patch.object(native, "proof_commands") as worker):
            current = api.plan()
            self.assertNotEqual(current["plans"], self.plans)
            with self.assertRaises(native.PlanMismatch):
                api.replay(self.packet, expected_plan=self.plan_path)
            worker.assert_not_called()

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
        self.assertNotIn("ACCEPTED", verify.human(report))

    @unittest.skipUnless(os.name == "posix", "pipe check requires POSIX")
    def test_broken_output_cannot_pass(self):
        read, write = os.pipe()
        os.close(read)
        try:
            run = subprocess.run([*CLI, "explain", self.plan_path, "--json"], stdout=write, timeout=15)
        finally:
            os.close(write)
        self.assertEqual(run.returncode, 1)
