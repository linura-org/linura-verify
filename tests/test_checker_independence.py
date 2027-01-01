"""J19 independent checker comparison and negative controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import checker_independence as checker  # noqa: E402


def report(checker_id="1", **changes):
    value = dict(format=checker.FORMAT, checker=checker_id * 64, kernel="2" * 64,
                 statement="3" * 64, inputs="4" * 64, proof="5" * 64,
                 status="ACCEPTED", reasons=("checked",))
    return value | changes


class CheckerIndependenceTests(unittest.TestCase):
    def test_matching_reports_require_different_checker_identities(self):
        result = checker.compare(report(), report("6"))
        self.assertTrue(result["match"])
        self.assertTrue(result["independent"])
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["qualification"], "INCONCLUSIVE")

    def test_scope_and_result_drift_are_retained(self):
        result = checker.compare(report(), report("6", kernel="7" * 64,
                                                   statement="8" * 64, inputs="9" * 64,
                                                   proof="a" * 64, status="REFUTED",
                                                   reasons=("counterexample",)))
        self.assertFalse(result["match"])
        self.assertEqual({gap["field"] for gap in result["gaps"]},
                         {"kernel", "statement", "inputs", "proof", "status", "reasons"})

    def test_same_checker_is_not_independent(self):
        with self.assertRaisesRegex(checker.CheckerEvidenceError, "not independent"):
            checker.compare(report(), report())

    def test_malformed_reports_fail_closed(self):
        for bad in checker.controls().values():
            with self.assertRaises(checker.CheckerEvidenceError):
                checker.validate(bad)

    def test_unrecognized_reason_shape_is_rejected(self):
        for reasons in ([], ("",), ("x" * 129,), ("checked", "checked")):
            with self.assertRaises(checker.CheckerEvidenceError):
                checker.validate(report(reasons=tuple(reasons)))


if __name__ == "__main__":
    unittest.main()
