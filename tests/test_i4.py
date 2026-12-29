"""Contract diagnostics and isolation. The native build runs the actual Lean worker."""

from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a5, evidence, i4, native, verification, verify  # noqa: E402
from tools.evidence import canonical  # noqa: E402


def band(low, high):
    return ["i8", str(low), str(high)]


def sample(a, b):
    return dict(formula="ranges", inputs=[band(*a)], result=band(*b))


def transcript(queries):
    # Exercise report assembly only. These rows have no proof authority.
    return "a" * 64, [dict(key=q["key"], negative=q["negative"], axioms=[]) for q in queries]


class MatrixReview(unittest.TestCase):
    def setUp(self):
        self.before, self.after = [native.ROOT / name for name in i4.EXAMPLES]
        self.base = json.loads(self.before.read_bytes())
        self.other = deepcopy(self.base)

    def test_diagnostics_never_replay_or_issue_decisions(self):
        for name, paths in (("explain", [self.before]), ("diff", [self.before, self.after])):
            with patch.object(i4, "check", side_effect=AssertionError):
                report = getattr(verification, name)(*paths)
            self.assertTrue(report["diagnostic_only"])
            self.assertNotIn("disposition", report)
            cmd = [sys.executable, "-I", "-B", native.ROOT / "tools/verify.py", name, *paths]
            self.assertEqual(subprocess.check_output(cmd + ["--json"]), canonical(report))
            self.assertEqual(subprocess.check_output(cmd).decode(), verify.human(report) + "\n")
        self.assertEqual(report["implication"], "unproved")
        self.assertTrue(all(not r["proofs"] and r["relation"] == "open" for r in report["entries"]))

    def test_exact_target_and_direction(self):
        with patch.object(i4, "check", side_effect=transcript) as worker:
            report = verification.diff(self.before, self.after, check_implication=True)
        goals, = worker.call_args.args
        self.assertEqual(len(set(q["key"] for q in goals)), 10)
        rows = report["entries"]
        self.assertEqual([r["relation"] for r in rows],
                         ["equivalent", "stronger", "incomparable", "equivalent", "weaker"])
        self.assertEqual(rows[1]["proofs"]["reverse"]["witness"]["reason"], "domain")
        self.assertEqual(rows[2]["proofs"]["implication"]["witness"]["value"], "0")
        self.assertEqual(rows[-1]["proofs"]["implication"]["witness"]["inputs"], ["-10", "0"])
        self.assertEqual(report["implication"], "refuted")
        self.assertIn("counterexample", verify.human(report))
        self.assertNotIn("disposition", report)

    def test_open_scope_does_not_borrow_proofs(self):
        for field, value in (("configuration", "changed"), ("requirement", "another"), ("target", "other"),
                             ("assumptions", {"resources": "Unbounded memory"}), ("axioms", []),
                             ("open", ["dependency"]), ("exclusions", []), ("semantics", "different"),
                             ("contract", {"formula": "threshold"})):
            other = deepcopy(self.base)
            other["entries"][0][field] = value
            with self.subTest(field=field), patch.object(i4, "check", side_effect=transcript) as worker:
                report = i4.compare(self.base, other, checked=True)
                self.assertEqual(report["implication"], "unproved")
                self.assertEqual(len(worker.call_args.args[0]), 8)
                unproved = [r for r in report["entries"] if not r["proofs"]]
                self.assertTrue(all(r["reasons"] for r in unproved))
                self.assertEqual(len(unproved), 2 if field in i4.KEY else 1)

    def test_full_configuration_key_and_missing_targets(self):
        a = self.other["entries"][0]
        self.other["entries"].append(dict(a, configuration="extra"))
        self.other["entries"].pop(1)
        with patch.object(i4, "check", side_effect=transcript):
            report = i4.compare(self.base, self.other, checked=True)
        self.assertEqual(report["implication"], "unproved")
        self.assertEqual({r["change_kind"] for r in report["entries"]}, {"added", "removed", "unchanged"})

    def test_evidence_only_and_unknown_axioms(self):
        self.base["entries"][0]["evidence"] = "a" * 64
        self.other["entries"][0]["evidence"] = "b" * 64
        row = i4.compare(self.base, self.other, checked=False)["entries"][0]
        self.assertEqual((row["change_kind"], row["implication"]), ("evidence_only", "unproved"))
        for snap in (self.base, self.other):
            snap["entries"][0]["axioms"] = ["Classical.choice"]
        row = i4.compare(self.base, self.other, checked=False)["entries"][0]
        self.assertEqual(row["reasons"], ["axiom_policy"])

    def test_reject_ambiguous_or_forged_inputs(self):
        row = self.base["entries"][0]
        for entries in ([], [row, row], [row] * 33, [dict(row, implication="proved")], [dict(row, evidence=True)],
                        [dict(row, contract={"formula": "unchecked"})], [dict(row, target="")],
                        [dict(row, open=["x"], discharged=["x"])], [dict(row, axioms=["z", "a"])]):
            with self.assertRaises(ValueError):
                i4.inventory(dict(self.base, entries=entries))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_bytes(canonical(self.base).replace(b'{"entries":', b'{"entries":[],"entries":'))
            with self.assertRaises(ValueError):
                verification.explain(path)
            path.write_bytes(canonical(dict(self.base, format=verification.FORMAT)))
            with self.assertRaises(ValueError):
                verification.diff(self.before, path, check_implication=True)

    def test_refusal_of_stale_partial_or_reordered_audits(self):
        qs = [dict(key=str(i), negative=bool(i)) for i in range(2)]
        _, rows = transcript(qs)
        i4.audit(qs, rows)
        for bad in (rows[:1], rows * 2, rows[::-1], [rows[0], rows[0]],
                    [dict(rows[0], axioms=["sorryAx"]), rows[1]], [dict(rows[0], negative=0), rows[1]]):
            with self.assertRaises(ValueError):
                i4.audit(qs, bad)
        with patch.object(i4, "check", side_effect=subprocess.TimeoutExpired("worker", 1)):
            error, code = verify.execute("diff", before=self.before, after=self.after, check_implication=True)
        self.assertEqual((code, error["reason"]), (5, "TIMEOUT"))
        self.assertNotIn("entries", error)

    def test_all_small_rectangles_against_set_inclusion(self):
        bands = [(i, j) for i in range(-2, 3) for j in range(i, 3)]
        values = {p: set(range(p[0], p[1] + 1)) for p in bands}
        for a, b, r, s in product(bands, repeat=4):
            q = i4.query("test", sample(a, r), sample(b, s))
            self.assertEqual(not q["negative"], values[b] <= values[a] and values[r] <= values[s])
            if q["negative"]:
                x, y = q["xs"][0] - 128, q["y"] - 128
                self.assertTrue(x in values[b] and y in values[r] and
                                (x not in values[a] or y not in values[s]))

    def test_scalar_widths_arity_limits_and_empty_domains(self):
        for ty in a5.TYPES:
            low, high = a5.bounds(ty)
            extent = [ty, str(low), str(high)]
            for size in (0, 32):
                c = dict(formula="ranges", inputs=[extent] * size, result=extent)
                self.assertEqual(i4.signature(c), (ty,) * (size + 1))
                self.assertFalse(i4.query("test", c, c)["negative"])
            for invalid in ([ty, "2", "1"], [ty, str(low - 1), "0"], [ty, "0", str(high + 1)],
                            [ty, "0", True], [ty, "-0", "0"], [ty, "00", "0"]):
                with self.assertRaises(ValueError):
                    i4.signature(dict(c, result=invalid))
            with self.assertRaises(ValueError):
                i4.signature(dict(c, inputs=[extent] * 33))
