"""J1 comparisons are development checks, never evidence for replay."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import assurance, evidence, native  # noqa: E402


class AdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        samples = list(assurance.corpus())
        cls.cases = {name: (case, result) for name, case, result in samples}
        if len(samples) != len(cls.cases):
            raise ValueError("duplicate comparison label")

    def test_vectors_and_full_scope(self):
        request, _, _, decision = assurance.vectors()
        case, result = self.cases["v1"]
        self.assertEqual(result["disposition"], decision["disposition"])
        self.assertEqual(result["reasons"], [row["reasons"] for row in decision["findings"]])
        self.assertEqual(case["expected"]["request"], evidence.record_ref("request", request)["sha256"])
        self.assertEqual(result["reasons"][0], ["MISSING_BRIDGE"])
        for name, size in (("model", 5), ("roots-63", 6), ("both", 12)):
            batch, accepted = self.cases[name]
            self.assertEqual(len(batch["required"]), size)
            self.assertEqual(accepted["disposition"], "ACCEPTED")
            for goal in batch["required"]:
                for dep in goal["deps"]:
                    self.assertLess(batch["order"].index(dep), batch["order"].index(goal["key"]["claim"]))

    def test_complete_mix_and_coverage(self):
        mixed = [result["disposition"] for name, (_, result) in self.cases.items() if name.startswith("mix-")]
        self.assertEqual(len(mixed), 16 * 9)
        self.assertEqual(set(mixed), set(evidence.SCHEMA["$defs"]["decision"]["properties"]["disposition"]["enum"]))
        roots = Counter(self.cases[f"roots-{i}"][1]["disposition"] for i in range(64))
        self.assertEqual(roots["ACCEPTED"], 1)
        self.assertEqual(self.cases["complementary"][1]["disposition"], "INCONCLUSIVE")
        self.assertEqual(self.cases["mix-0-CHECKED-COUNTEREXAMPLE"][1]["reasons"][0],
                         ["CHECKED", "COUNTEREXAMPLE", "PROOF_AND_REFUTATION"])

    def test_mutation_is_visible_to_both_readers(self):
        for name in ("cycle", "missing-root", "wrong-assumptions"):
            case, result = self.cases[name]
            self.assertNotEqual(case["required"], [row["goal"] for row in case["rows"]])
            self.assertEqual(result["disposition"], "INVALID")
        for name in ("graph-request", "bundle-request", "bundle-graph", "stale-bundle"):
            case, result = self.cases[name]
            self.assertEqual(sum(v != case["observed"][k] for k, v in case["expected"].items()), 1)
            self.assertEqual(result["disposition"], "INVALID")
        for name in ("revoked-checker", "revoked-premise"):
            case, result = self.cases[name]
            self.assertEqual(case["issues"], [])
            self.assertEqual(result["disposition"], "INVALID")
            self.assertEqual(len(case["revoked"]), 1)

    def test_identity_projection_preserves_equality_and_enum_values(self):
        for name, (batch, _) in self.cases.items():
            encoded = assurance.symbols(batch)
            seen = {}

            def check(original, symbol, field=None):
                if field in ("kind", "code", "issues"):
                    self.assertEqual(original, symbol)
                elif isinstance(original, str):
                    self.assertIs(type(symbol), int)
                    self.assertEqual(seen.setdefault(original, symbol), symbol)
                elif isinstance(original, list):
                    for left, right in zip(original, symbol, strict=True):
                        check(left, right)
                else:
                    self.assertEqual(set(original), set(symbol))
                    for k in original:
                        check(original[k], symbol[k], k)

            with self.subTest(case=name):
                check(dict(batch, bridge="B"), encoded)
                self.assertEqual(len(set(seen.values())), len(seen))

    def test_comparison_refuses_disagreement_or_truncated_output(self):
        case, result = self.cases["both"]
        rows = [("both", case, result)]
        data = evidence.canonical(result)
        assurance.compare(rows, data)
        changed = deepcopy(result)
        changed["reasons"][0] = ["TIMEOUT"]
        for bad in (data[:-1], data * 2, b"", evidence.canonical(changed),
                    evidence.canonical(dict(result, disposition="INVALID")),
                    evidence.canonical(dict(result, issues=["STALE_TRUST"]))):
            with self.assertRaises(ValueError):
                assurance.compare(rows, bad)

    def test_assurance_files_do_not_enter_public_replay(self):
        self.assertFalse(any("Admission" in path or "assurance" in path for path in native.CONSUMER_INPUTS))
