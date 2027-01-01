"""F7 load-use revalidation and withdrawal controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import load_eligibility as eligibility  # noqa: E402


def record(**changes):
    value = dict(format=eligibility.FORMAT, image="1" * 64, manifest="2" * 64,
                 entry="entry", load_base=0x1000, target="3" * 64, runtime="4" * 64,
                 toolchain="5" * 40, policy_epoch="6" * 64, source="7" * 64, revoked=False)
    return value | changes


class LoadEligibilityTests(unittest.TestCase):
    def test_unchanged_inputs_are_eligible_only_for_diagnostic_use(self):
        report = eligibility.revalidate(record(), record())
        self.assertTrue(report["eligible"])
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["qualification"], "INCONCLUSIVE")

    def test_image_and_manifest_changes_withhold_use(self):
        report = eligibility.revalidate(record(), record(image="8" * 64, manifest="9" * 64))
        self.assertFalse(report["eligible"])
        self.assertEqual({gap["field"] for gap in report["gaps"]}, {"image", "manifest"})

    def test_runtime_inputs_and_revocation_are_rechecked(self):
        report = eligibility.revalidate(record(), record(runtime="8" * 64, policy_epoch="9" * 64,
                                                         revoked=True, target="a" * 64))
        self.assertFalse(report["eligible"])
        self.assertEqual({gap["field"] for gap in report["gaps"]},
                         {"runtime", "policy_epoch", "target", "revoked"})

    def test_entry_base_toolchain_and_source_changes_are_visible(self):
        report = eligibility.revalidate(record(), record(entry="other", load_base=0x2000,
                                                         toolchain="8" * 40, source="9" * 64))
        self.assertFalse(report["eligible"])
        self.assertEqual({gap["field"] for gap in report["gaps"]},
                         {"entry", "load_base", "toolchain", "source"})

    def test_malformed_records_fail_closed(self):
        for bad in eligibility.controls().values():
            with self.assertRaises(eligibility.EligibilityError):
                eligibility.validate(bad)


if __name__ == "__main__":
    unittest.main()
