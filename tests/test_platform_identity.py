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

    def test_each_identity_is_independently_required(self):
        first, second = record(), record(run="6", target="7")
        for key in ("run", "source", "target"):
            with self.subTest(key=key), self.assertRaises(identity.PlatformEvidenceError):
                identity.compare(first, second | {key: first[key]})

    def test_scope_and_result_gaps_retain_both_inputs(self):
        first, second = record(), record(run="6", target="7", result="8", revision="a"*40,
                                        platform="arm64", configuration="debug", toolchain="new", kernel="other")
        report = identity.compare(first, second)
        self.assertFalse(report["match"])
        self.assertEqual([gap["field"] for gap in report["gaps"]],
                         ["revision", "platform", "kernel", "toolchain", "configuration", "result"])
        for gap in report["gaps"]:
            self.assertEqual((gap["first"], gap["second"]), (first[gap["field"]], second[gap["field"]]))
        second.clear()
        self.assertEqual(report["observations"]["second"]["result"], "8"*64)

    def test_nonphysical_classifications_always_leave_a_gap(self):
        for left in identity.KINDS:
            for right in identity.KINDS:
                if left == right == "physical":
                    continue
                report = identity.compare(record(kind=left), record(run="6", target="7", kind=right))
                self.assertFalse(report["match"])
                self.assertTrue(report["diagnostic_only"])
                self.assertEqual(report["qualification"], "INCONCLUSIVE")
                self.assertEqual(report["gaps"], [{"field": "physical_unconfirmed", "first": left, "second": right}])

    def test_description_limits_and_conflicting_labels(self):
        for key in ("platform", "kernel", "toolchain", "configuration"):
            identity.validate(record(**{key: "x"*128}))
            for bad in ("", "  ", " padded", "padded ", "x"*129, "x\n", "á", []):
                with self.assertRaises(identity.PlatformEvidenceError):
                    identity.validate(record(**{key: bad}))
            for label in ("SIMULATOR", "cpu-simulation", "x86 QEMU8", "emulated_host", "Simulated"):
                with self.assertRaises(identity.PlatformEvidenceError):
                    identity.validate(record(**{key: label}))
                identity.validate(record(kind="simulation", **{key: label}))

    def test_exact_record_revision_and_digest_types(self):
        valid = record()
        for key in valid:
            for bad in ({k: v for k, v in valid.items() if k != key}, valid | {key: []}):
                with self.assertRaises(identity.PlatformEvidenceError):
                    identity.validate(bad)
        for key in ("revision", "run", "target", "source", "result"):
            width = len(valid[key])
            for bad in ("a"*(width-1), "a"*(width+1), "0"*width, "A"*width, "g"*width, "a"*width+"\n"):
                with self.assertRaises(identity.PlatformEvidenceError):
                    identity.validate(valid | {key: bad})
        for bad in (None, {}, [], record(extra=True), record(kind="hardware"), record(format="v2")):
            with self.assertRaises(identity.PlatformEvidenceError):
                identity.compare(valid, bad)

    def test_malformed_records_fail_closed(self):
        for bad in identity.controls().values():
            with self.assertRaises(identity.PlatformEvidenceError):
                identity.validate(bad)


if __name__ == "__main__":
    unittest.main()
