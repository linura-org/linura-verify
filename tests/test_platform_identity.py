"""G4 platform identity and independent observation controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import platform_identity as identity  # noqa: E402


def record(run="1", target="2", result="5", kind="physical", **changes):
    value = dict(format=identity.FORMAT, run=run * 64, target=target * 64,
                 revision="3" * 40, platform="x86_64", kernel="linux",
                 toolchain="rust-pinned", configuration="release", kind=kind,
                 source=("4" if run == "1" else "9") * 64, result=result * 64)
    return value | changes


class PlatformIdentityTests(unittest.TestCase):
    def test_complete_record_returns_stable_scope(self):
        scope = identity.validate(record())
        self.assertEqual(scope["revision"], "3" * 40)
        self.assertEqual(scope["configuration"], "release")

    def test_independent_matching_records_are_diagnostic_only(self):
        report = identity.compare(record(), record(run="6", target="7"))
        self.assertTrue(report["match"])
        self.assertTrue(report["independent"])
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["qualification"], "INCONCLUSIVE")

    def test_changed_scope_and_result_are_explicit_gaps(self):
        report = identity.compare(record(), record(run="6", target="7", result="8",
                                                   kernel="different", kind="simulation"))
        self.assertFalse(report["match"])
        self.assertEqual({gap["field"] for gap in report["gaps"]},
                         {"kernel", "result", "physical_unconfirmed"})

    def test_reused_identities_fail_independence(self):
        for changes in ({}, {"target": "2" * 64}, {"source": "4" * 64}):
            with self.assertRaises(identity.PlatformEvidenceError):
                identity.compare(record(), record(run="6", **changes))

    def test_malformed_records_fail_closed(self):
        for bad in identity.controls().values():
            with self.assertRaises(identity.PlatformEvidenceError):
                identity.validate(bad)


if __name__ == "__main__":
    unittest.main()
