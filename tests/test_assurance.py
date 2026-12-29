"""J1 and J2 comparisons are development checks, never evidence for replay."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import assurance, evidence, native  # noqa: E402


def differences(case):
    expected = case["expected"]
    links = dict(expected, graphRequest=expected["request"], bundleRequest=expected["request"],
                 bundleGraph=expected["graph"])
    return {(link, field) for link, ref in links.items() for field in ref
            if ref[field] != case["observed"][link][field]}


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
        self.assertEqual(case["expected"]["request"], evidence.record_ref("request", request))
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
            self.assertEqual(len({link for link, _ in differences(case)}), 1)
            self.assertEqual(result["disposition"], "INVALID")
        for name in ("revoked-checker", "revoked-premise"):
            case, result = self.cases[name]
            self.assertEqual(case["issues"], [])
            self.assertEqual(result["disposition"], "INVALID")
            self.assertEqual(len(case["revoked"]), 1)

    def test_each_link_field_changes_in_isolation(self):
        seen = set()
        for name, (case, result) in self.cases.items():
            if not name.startswith("link-"):
                continue
            with self.subTest(case=name):
                self.assertEqual(result, dict(disposition="INVALID"))
                delta = differences(case)
                self.assertEqual(len(delta), 1)
                self.assertEqual(differences(assurance.symbols(case)), delta)
                self.assertTrue(seen.isdisjoint(delta))
                seen.update(delta)
        self.assertEqual(seen, {(link, field) for link in ("graphRequest", "bundleRequest", "bundleGraph",
                                                          "request", "graph", "bundle")
                               for field in ("kind", "revision", "bytes", "sha256")})

    def test_length_only_regression(self):
        case, _ = self.cases["link-decision-graph-bytes"]
        self.assertEqual(differences(case), {("graph", "bytes")})
        expected = case["expected"]["graph"]
        self.assertEqual(case["observed"]["graph"], dict(expected, bytes=expected["bytes"] + 1))
        self.assertEqual(expected, self.cases["roots-63"][0]["expected"]["graph"])

    def test_substitutions_leave_the_consumer_or_submission_fixed(self):
        base, _ = self.cases["roots-63"]
        before = deepcopy(base)
        controls = list(assurance.binding_controls(base))
        self.assertEqual(base, before)
        self.assertEqual(len(controls), 20)
        self.assertEqual(len({name for name, _, _ in controls}), 20)
        for name, batch, result in controls:
            with self.subTest(case=name):
                self.assertEqual(result, dict(disposition="INVALID"))
                _, role, field = name.split("-")
                encoded = assurance.symbols(batch)
                row = encoded["rows"][0]
                candidate = row["candidates"][0]
                if role == "statement":
                    left, right = row["goal"]["statement"], encoded["required"][0]["statement"]
                elif role == "approval":
                    left, right = encoded["approved"][0], candidate["checker"]
                else:
                    left, right = row["results"][0]["used"][role], candidate[role]
                self.assertEqual({k for k in right if left[k] != right[k]}, {field})
                self.assertEqual(batch["rows"][0]["candidates"], base["rows"][0]["candidates"])
                self.assertEqual(batch["required"], base["required"])
                self.assertFalse(differences(batch))

    def test_identity_projection_preserves_equality_and_enum_values(self):
        for name, (batch, _) in self.cases.items():
            encoded = assurance.symbols(batch)
            seen = {}

            def check(original, symbol, field=None):
                if field in ("kind", "code", "issues", "revision", "bytes"):
                    self.assertIs(type(original), type(symbol))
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
        result = dict(result, caseId=0)
        data = evidence.canonical(result)
        assurance.compare(rows, data)
        changed = deepcopy(result)
        changed["reasons"][0] = ["TIMEOUT"]
        for bad in (data[:-1], data * 2, b"", evidence.canonical(changed),
                    evidence.canonical(dict(result, disposition="INVALID")),
                    evidence.canonical(dict(result, issues=["STALE_TRUST"]))):
            with self.assertRaises(ValueError):
                assurance.compare(rows, bad)

    def test_invalid_controls_cannot_repeat_or_swap_output(self):
        rows = list(assurance.binding_controls(self.cases["roots-63"][0]))[:2]

        def line(index):
            return evidence.canonical(dict(caseId=index, disposition="INVALID", issues=[], reasons=[["CHECKED"]] * 6))

        assurance.compare(rows, line(0) + line(1))
        with self.assertRaisesRegex(ValueError, "incomplete J1 rows"):
            assurance.compare(rows, line(0) + evidence.canonical(dict(caseId=1, disposition="INVALID",
                                                                     issues=[], reasons=[])))
        for data in (line(0) * 2, line(1) + line(0), line(False) + line(True)):
            with self.assertRaisesRegex(ValueError, "wrong J1 output"):
                assurance.compare(rows, data)

    def test_assurance_files_do_not_enter_public_replay(self):
        self.assertFalse(any("Admission" in path or "assurance" in path for path in native.CONSUMER_INPUTS))
