"""J15 checks the actual summary implementation under a consumer-owned scope."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import evidence, native, replay, trust_refinement as refinement  # noqa: E402
from tools.incremental import Fact  # noqa: E402


class RefinementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = refinement.sources()
        cls.details = refinement.measurement(cls.files)
        cls.table = cls.details["table"]
        cls.scope = cls.details["scope"]
        cls.proof = refinement.certificate(cls.scope, cls.table)
        cls.before, cls.after = refinement.inventories(cls.files, cls.table)
        cls.expected = refinement.original()

    def test_complete_domain_and_actual_original(self):
        self.assertIs(evidence.summarize, replay.summarize)
        with patch.object(replay, "summarize", wraps=replay.summarize) as invoked:
            outcomes = dict(zip(refinement.domain(), refinement.original(), strict=True))
            self.assertEqual(invoked.call_count, 2048)
        self.assertEqual(len(outcomes), 2048)
        self.assertEqual(Counter(outcomes.values()), {0: 1988, 1: 28, 2: 16, 3: 13, 4: 3})
        # Required, proved, refuted and flags. No pooling and no foreign success.
        for args, verdict in (((3, 3, 0, 0), "ACCEPTED"), ((3, 1, 0, 0), "INCONCLUSIVE"),
                              ((3, 3, 0, 1), "INCONCLUSIVE"), ((3, 3, 0, 3), "UNSUPPORTED"),
                              ((3, 1, 2, 3), "REFUTED"), ((3, 1, 2, 7), "INVALID"),
                              ((3, 1, 1, 0), "INVALID"), ((3, 7, 0, 0), "INVALID"),
                              ((0, 0, 0, 0), "INVALID")):
            self.assertEqual(refinement.VERDICTS[outcomes[args]], verdict)

    def test_only_one_client_replaces_the_step(self):
        trace = refinement.impact(self.before, self.after)
        self.assertEqual(trace["affected"], ["decision", "priority"])
        self.assertEqual(trace["shared"], ["decoder", "host", "kernel", "model", "python", "retained"])
        self.assertEqual(trace["python_before"], ["decision", "retained"])
        self.assertEqual(trace["python_after"], ["retained"])
        self.assertNotEqual(trace["before"], trace["after"])

    def test_missing_dependencies_and_cycles(self):
        for dependency in ("missing", "decision"):
            changed = dict(self.after, priority=Fact(b"rule", (("bad", dependency),)))
            with self.assertRaises(ValueError):
                refinement.impact(self.before, changed)

    def test_new_required_premise_and_changed_meaning(self):
        priority = self.after["priority"]
        for after in (dict(self.after, host=Fact(b"new host")),
                      dict(self.after, extra=Fact(b"new premise")),
                      dict(self.after, priority=Fact(priority.value, priority.edges + (("extra", "python"),))),
                      dict(self.after, priority=Fact(priority.value, priority.edges[:-1])),
                      dict(self.after, retained=Fact(b"old client", (("step", "priority"),)))):
            with self.assertRaisesRegex(ValueError, "unapproved trust change"):
                refinement.impact(self.before, after)

    def test_checker_subject_target_and_domain_bind_scope(self):
        for key in ("tools/replay.py", "lean/Admission.lean", "lean/DispositionReplay.lean",
                    "lean/DispositionTable.lean", "tools/isolate.py", "lean-toolchain"):
            files = dict(self.files, **{key: self.files[key] + b"\n"})
            self.assertNotEqual(refinement.policy(files, self.table)["scope"], self.scope)
        with patch.object(refinement, "KEYS", refinement.KEYS[::-1]):
            self.assertNotEqual(refinement.policy(self.files, self.table)["scope"], self.scope)
        with patch.object(refinement, "domain", return_value=refinement.domain()[:-1]):
            self.assertNotEqual(refinement.policy(self.files, self.table)["scope"], self.scope)

    def test_forged_and_incomplete_observations(self):
        report = dict(scope=self.scope, table=self.table, outputs=self.expected, axioms=[])
        refinement.audit(report, self.scope, self.table)
        for fields in (dict(scope="wrong"), dict(table=self.table+1), dict(verifier="self"),
                       dict(axioms=["Classical.choice"]), dict(outputs=self.expected[:-1]),
                       dict(outputs=self.expected + [0]), dict(outputs=self.expected[::-1])):
            with self.assertRaises(ValueError):
                refinement.audit(dict(report, **fields), self.scope, self.table)
        for value in (False, 0.0, "0", 4):
            with self.assertRaisesRegex(ValueError, r"disagreement at \(0, 0, 0, 0\)"):
                refinement.compare_outputs([value, *self.expected[1:]])

    def test_changed_original_detected_even_if_prior_observations_agreed(self):
        with patch.object(replay, "summarize", return_value="INVALID"):
            with self.assertRaisesRegex(ValueError, "disagreement"):
                refinement.compare_outputs(self.expected)

    def test_missing_proof_clears_old_report_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for path in ("inventory.json", "checked.json"):
                (work / path).write_bytes(b"old success")

            def reject(module):
                self.assertEqual(module, "DispositionReplay.lean")
                self.assertEqual((work / "scope").read_text(), self.scope)
                self.assertEqual((work / "proofs.json").read_bytes(), b"")
                if partial:
                    (work / "inventory.json").write_bytes(b"partial")
                raise subprocess.CalledProcessError(
                    1, ["lean"], output=f"{module}:1:2: error: missing disposition proof".encode())

            with (patch.object(replay, "summarize", side_effect=AssertionError("fallback")),
                  patch.object(refinement, "propose", side_effect=AssertionError("producer"))):
                partial = False
                self.assertEqual(refinement.check(work, reject, self.table, None), "INCONCLUSIVE")
                partial = True
                with self.assertRaisesRegex(ValueError, "rejected terms left output"):
                    refinement.check(work, reject, self.table, None)
                with self.assertRaisesRegex(ValueError, "negative control passed"):
                    refinement.check(work, lambda _: None, self.table, None)

    def test_selected_table_is_data(self):
        for table in (True, -1, 5**16, "not a table"):
            with self.assertRaisesRegex(ValueError, "invalid J15 table"):
                refinement.policy(self.files, table)
        with patch.object(refinement, "propose", side_effect=AssertionError("producer")):
            plan = refinement.policy(self.files, self.table+1)
        self.assertNotEqual(plan["scope"], self.scope)
        self.assertEqual(plan["before"], self.details["before"])
        self.assertNotEqual(plan["after"], self.details["after"])

    def test_proof_transport_and_isolation(self):
        self.assertEqual(set(json.loads(self.proof)), {"scope", "table", "term"})
        self.assertTrue({"tools/trust_refinement.py", "lean/DispositionTable.lean",
                         "lean/DispositionReplay.lean"}.isdisjoint(native.CONSUMER_INPUTS))
        if sys.platform == "linux":
            from tools import isolate
            self.assertEqual(isolate.OUTPUTS["DispositionReplay.lean"], ("checked.json", "inventory.json"))
        with tempfile.TemporaryDirectory() as tmp:
            for bad in (b"", b"x" * 4097, {"verified": True}):
                with self.assertRaisesRegex(ValueError, "proof size"):
                    refinement.check(Path(tmp), self.fail, self.table, bad)
            with self.assertRaises(TimeoutError):
                refinement.check(Path(tmp), lambda _: self._timeout(), self.table, self.proof)

    @staticmethod
    def _timeout():
        raise TimeoutError()

    def test_measurement_pins_all_three_phases(self):
        rows = dict.fromkeys(refinement.PHASES, self.details)
        refinement.validate(rows)
        for key in rows:
            with self.assertRaises(ValueError):
                refinement.validate({k: v for k, v in rows.items() if k != key})
        for key in self.details:
            with self.assertRaises(ValueError):
                refinement.validate(dict.fromkeys(rows, dict(self.details, **{key: False})))
