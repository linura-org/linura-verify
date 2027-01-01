"""Mixed shared/mutable loan exclusion and release-order regressions."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import mixed_loans  # noqa: E402


class MixedLoanTests(unittest.TestCase):
    def test_simultaneous_loans_are_rejected(self):
        self.assertEqual(mixed_loans.inspect(("shared", "mutable")), "rejected")
        self.assertEqual(mixed_loans.inspect(("mutable", "shared")), "rejected")

    def test_release_allows_the_other_kind(self):
        self.assertEqual(mixed_loans.inspect(("shared", "release", "mutable")), "accepted")
        self.assertEqual(mixed_loans.inspect(("mutable", "release", "shared")), "accepted")

    def test_owner_update_is_blocked_by_either_loan(self):
        self.assertEqual(mixed_loans.inspect(("shared", "update")), "rejected")
        self.assertEqual(mixed_loans.inspect(("mutable", "update")), "rejected")

    def test_complete_corpus_and_controls(self):
        self.assertEqual(mixed_loans.corpus(), mixed_loans.EXPECTED)
        self.assertEqual(set(mixed_loans.controls()), {
            "valid", "shared_then_mutable", "mutable_then_shared", "update_shared", "update_mutable"})


if __name__ == "__main__":
    unittest.main()
