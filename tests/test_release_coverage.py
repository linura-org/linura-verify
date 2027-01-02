"""S4 diagnostic coverage cannot qualify or authorize a release."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.release_coverage import example, synthetic_outputs  # noqa: E402
from tools import evidence, native, release_checks, release_coverage as coverage, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class Coverage(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.plan, self.data = example()
        self.path, self.records, self.evidence = root / "plan.json", root / "observations.json", root / "evidence.json"
        self.path.write_bytes(canonical(self.plan))
        self.pin = self.data["plan"]

    def inspect(self):
        self.records.write_bytes(canonical(self.data))
        self.evidence.write_bytes(canonical(synthetic_outputs(self.data)))
        return coverage.inspect(self.path, self.records, self.evidence, expect_plan=self.pin)

    def test_exact_inventory_any_order_and_cli_never_approves(self):
        report = self.inspect()
        self.assertEqual((report["required"], report["supplied"], report["gaps"]), (56, 56, []))
        self.assertTrue(report["diagnostic_only"])
        self.assertNotIn("disposition", report)
        self.assertEqual(report["qualification"], "INCONCLUSIVE")
        self.data["rows"].reverse()
        other = self.inspect()
        self.assertNotEqual(other["observations"], report["observations"])
        self.assertFalse(other["gaps"])
        cli = [sys.executable, "-I", "-B", native.ROOT / "tools/release_coverage.py",
               self.path, self.records, self.evidence, "--expect-plan", self.pin]
        run = subprocess.run(cli, capture_output=True, timeout=15)
        self.assertEqual((run.returncode, run.stdout), (5, canonical(other)))
        self.assertNotIn(b"synthetic observation", run.stdout)
        self.evidence.write_bytes(canonical(dict(format=coverage.EVIDENCE, plan=self.pin, rows=[])))
        with self.assertRaises(ValueError):
            coverage.inspect(self.path, self.records, self.evidence, expect_plan=self.pin)
        for args in (cli[:-2], cli + cli[-2:], cli[:-1] + ["0" * 64]):
            run = subprocess.run(args, capture_output=True, timeout=15)
            self.assertEqual((run.returncode, run.stdout), (2, b""))

    def test_changed_context_stales_every_old_observation_in_that_scope(self):
        for name in self.plan["scopes"][0]["context"]:
            context = self.plan["scopes"][0]["context"]
            previous = context[name]
            context[name] = "0" * 64
            raw = canonical(self.plan)
            self.pin = self.data["plan"] = trust.digest(raw)
            self.path.write_bytes(raw)
            gaps = self.inspect()["gaps"]
            with self.subTest(field=name):
                self.assertEqual(sorted(g["reason"] for g in gaps), ["missing"] * 28 + ["unexpected"] * 28)
            context[name] = previous

    def test_consumer_pin_before_observations_and_inventory_drift(self):
        with patch.object(coverage, "inventory", side_effect=AssertionError), self.assertRaisesRegex(ValueError, "pin"):
            coverage.inspect(self.path, self.records, self.evidence, expect_plan="0" * 64)
        _, labels = coverage.inventory()
        with patch.object(coverage, "inventory", return_value=("1" * 64, labels)), self.assertRaises(ValueError):
            coverage.inspect(self.path, self.records, self.evidence, expect_plan=self.pin)
        self.data["plan"] = "0" * 64
        with self.assertRaises(ValueError):
            self.inspect()

    def test_consumer_cannot_omit_a_requirement_or_declare_a_waiver(self):
        scope = self.plan["scopes"][0]
        controls = scope["controls"]
        context = scope["context"]
        for scopes in ([], [scope, scope], [scope] * (coverage.MAX_SCOPES + 1),
                       [dict(scope, approval=True)], [dict(scope, context=dict(context, revision="main"))],
                       [dict(scope, context=dict(context, checker=True))],
                       [dict(scope, controls=dict(controls, Q09=dict(controls["Q09"], exempt=True)))],
                       [dict(scope, controls={k: v for k, v in controls.items() if k != "Recovery"})]):
            raw = canonical(dict(self.plan, scopes=scopes))
            self.pin = self.data["plan"] = trust.digest(raw)
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.inspect()

    def test_no_pooling_and_no_winner_among_conflicting_observations(self):
        rows = self.data["rows"]
        split = len(rows) // 2
        a, b = rows[:split], rows[split:]
        self.data["rows"] = a[::2] + b[1::2]
        self.assertEqual({r["label"] for r in self.data["rows"]}, set(coverage.inventory()[1]))
        self.assertEqual(len(self.inspect()["gaps"]), split)
        for duplicate in (rows[0], dict(rows[0], observation="contradiction")):
            self.data["rows"] = rows + [duplicate]
            current, labels = coverage.inventory()
            expected = coverage.requirements(self.plan, current, labels)
            gap, = coverage.compare(coverage.project(expected, labels, self.data, self.pin))
            self.assertEqual(gap["reason"], "duplicate")
            if duplicate == rows[0]:
                self.assertEqual(self.inspect()["gaps"], [gap])
            else:
                with self.assertRaisesRegex(ValueError, "unbound"):
                    self.inspect()

    def test_procedure_input_result_and_scope_are_not_interchangeable(self):
        row = self.data["rows"][0]
        for field in ("input", "procedure", "observation"):
            self.data["rows"][0] = dict(row, **{field: "1" * 64})
            gap, = self.inspect()["gaps"]
            self.assertEqual(gap["changed"], ["result" if field == "observation" else field])
        self.data["rows"][0] = dict(row, scope=self.data["rows"][-1]["scope"])
        current, labels = coverage.inventory()
        expected = coverage.requirements(self.plan, current, labels)
        trial = coverage.project(expected, labels, self.data, self.pin)
        self.assertEqual(sorted(g["reason"] for g in coverage.compare(trial)), ["duplicate", "missing"])
        with self.assertRaisesRegex(ValueError, "unbound"):
            self.inspect()

    def test_noncanonical_oversized_and_untrusted_fields(self):
        row = self.data["rows"][0]
        for value in (dict(approved=True), dict(label="Q22"), dict(procedure="x"),
                      *(dict(observation=v) for v in (False, None, "  ", "x" * 513, "line\nbreak"))):
            self.data["rows"][0] = dict(row, **value)
            with self.assertRaises(ValueError):
                self.inspect()
        self.data["rows"] = [row] * 449
        with self.assertRaises(ValueError):
            self.inspect()
        for data in (b'{"rows":[],"rows":[]}\n', b" " * (1 + evidence.MAX_RECORD), b"{}"):
            self.records.write_bytes(data)
            with self.assertRaises(ValueError):
                coverage.inspect(self.path, self.records, self.evidence, expect_plan=self.pin)

    def test_build_comparison_rejects_missing_reordered_or_wrong_answers(self):
        cases = list(release_checks.cases())
        self.assertEqual(len(cases), 64)
        rows = [canonical(dict(caseId=i, complete=wanted)) for i, (_, _, wanted) in enumerate(cases)]
        raw = b"".join(rows)
        release_checks.compare(cases, raw)
        for output in (raw[:-1], b"".join(rows[1:]), b"".join(rows[::-1]),
                       raw.replace(b"true", b"false", 1), raw.replace(b"true", b"1", 1)):
            with self.assertRaises(ValueError):
                release_checks.compare(cases, output)
        trial = deepcopy(cases[0][1])
        trial["observed"].pop()
        trial["expected"].pop()
        with self.assertRaises(ValueError):
            coverage.compare(trial)
        self.assertNotIn("tools/release_coverage.py", native.CONSUMER_INPUTS)

    def test_evidence_has_exact_keys_outputs_and_plan(self):
        report = self.inspect()
        self.assertEqual(report["evidence"], trust.digest(self.evidence.read_bytes()))
        data = synthetic_outputs(self.data)
        rows = data["rows"]
        row = rows[0]
        self.evidence.write_bytes(canonical(dict(data, rows=rows[::-1])))
        other = coverage.inspect(self.path, self.records, self.evidence, expect_plan=self.pin)
        self.assertNotEqual(other["evidence"], report["evidence"])
        self.assertEqual(other["gaps"], [])
        for bad in [dict(data, plan="0"*64), dict(data, rows=rows[:-1]), dict(data, rows=rows+[row]),
                    dict(data, rows=rows+[dict(row, scope="0"*64)]), dict(data, rows=[row]*449),
                    *(dict(data, rows=[item]+rows[1:]) for item in
                      (None, dict(row, output="other"), dict(row, label="Q22"), dict(row, extra=True),
                       dict(row, output=""), dict(row, output="x"*513), dict(row, output="line\nbreak")))]:
            self.evidence.write_bytes(canonical(bad))
            with self.assertRaises(ValueError):
                coverage.inspect(self.path, self.records, self.evidence, expect_plan=self.pin)
        cli = [sys.executable, "-IB", native.ROOT / "tools/release_coverage.py",
               self.path, self.records, self.evidence, "--expect-plan", self.pin]
        run = subprocess.run(cli, capture_output=True, timeout=15)
        self.assertEqual((run.returncode, run.stdout), (2, b""))


if __name__ == "__main__":
    unittest.main()
