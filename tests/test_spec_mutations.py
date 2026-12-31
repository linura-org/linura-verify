"""A mutation score can expose a missing clause. It never authorizes replay."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples import check_design  # noqa: E402
from tools import length_field, spec_mutations as m  # noqa: E402


class SpecificationMutations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = m.report()

    def test_constant_survives_only_with_missing_value(self):
        a, b = self.rows["implementations"], self.rows["contracts"]
        self.assertEqual(a["constant"], b["restored_credit"])
        self.assertEqual(a["constant"]["failures"], 32640)
        self.assertEqual(a["constant"]["first"], dict(input=(0, 0), observed=255, required=0))
        self.assertEqual(b["range_only"]["status"], "survived")
        for value in (False, 1.0, -1, 256):
            self.assertFalse(m.range_only(0, value))
        self.assertTrue(m.credit_exact(255, 255))

    def test_error_clause_and_mandatory_examples(self):
        a, b = self.rows["implementations"], self.rows["contracts"]
        self.assertEqual(a["always_error"], b["restored_field"])
        self.assertEqual(a["always_error"]["failures"], 65818)
        self.assertEqual(b["success_only"]["status"], "survived")
        expected = length_field.oracle(bytes.fromhex(a["always_error"]["first"]["input"]))
        self.assertEqual(expected, bytes.fromhex("0302000000"))
        self.assertTrue(m.success_only(expected, expected))
        self.assertTrue(m.success_only(expected, b"\x00"))
        for invalid in (b"", b"\x03", b"\x00\x01", b"\xff", length_field.oracle(b"\0\0trailing")):
            self.assertFalse(m.success_only(expected, invalid))

    def test_budget_is_local_to_this_search(self):
        a = self.rows["implementations"]
        self.assertEqual(a["swapped"]["theorem"], "SpecMutations.swapEquivalent")
        self.assertEqual(a["wrapping"]["status"], "unresolved")
        self.assertEqual(a["wrapping"]["checked"], 256)
        more = m.trial(m.credit_cases(), lambda pair: check_design.wrapping(*pair),
                       m.credit_exact, total=m.PAIRS, budget=512)
        self.assertEqual(more["first"]["input"], (1, 255))
        self.assertEqual(more["status"], "detected")

    def test_domain_and_behavior_are_required(self):
        case = [((0, 0), 0)]
        for inputs, size in (([], 0), ([], 1), (case, 2), (case * 2, 1)):
            with self.assertRaises(ValueError):
                m.trial(inputs, lambda pair: 0, m.credit_exact, total=size)
        with self.assertRaises(ValueError):
            m.trial(case, lambda pair: None, m.credit_exact, total=1)
        for limit in (False, True, 0, -1, 2):
            with self.assertRaises(ValueError):
                m.trial(case, lambda pair: 0, m.credit_exact, total=1, budget=limit)

    def test_bind_report_and_parser_scope(self):
        parser = dict(cases=length_field.CASE_COUNT, subject="a" * 64, corpus="b" * 64, expected="c" * 64)
        scope = m.measurement(parser, self.rows)
        observed = {"parser.model": parser, m.PHASE: scope}
        m.validate(observed)
        with self.assertRaises(ValueError):
            m.validate(observed | {"parser.model": dict(parser, corpus="d" * 64)})
        changed = deepcopy(observed)
        changed[m.PHASE]["results"]["contracts"]["success_only"]["status"] = "equivalent"
        with self.assertRaises(ValueError):
            m.validate(changed)
        with self.assertRaises(ValueError):
            m.validate({"parser.model": parser})
