"""Mixed shared/mutable loan exclusion and release-order regressions."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a4, mixed_loans, mutable_checks, native  # noqa: E402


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

    def test_same_kind_preserves_every_live_loan(self):
        self.assertEqual(mixed_loans.inspect(("shared", "shared")), "accepted")
        self.assertEqual(mixed_loans.inspect(("mutable", "mutable")), "rejected")
        self.assertEqual(mixed_loans.inspect(("shared", "shared", "update")), "rejected")
        self.assertEqual(mixed_loans.inspect(("shared", "release", "update")), "accepted")
        self.assertEqual(len(mixed_loans.corpus()), 8)
        with patch.object(mixed_loans, "product", return_value=[]), self.assertRaisesRegex(ValueError, "corpus drift"):
            mixed_loans.corpus()

    def test_reject_invalid_routes_including_after_an_exclusion(self):
        for route in ((), ("release",), ("shared", "release", "release"), ("acquire",), (True,),
                      ("shared", "mutable", "unknown"), ("shared",) * 4, ["shared"]):
            with self.subTest(route=route), self.assertRaises(ValueError):
                mixed_loans.inspect(route)

    def test_isolated_crates_and_extra_source_rejection(self):
        self.assertEqual(set(a4.read_crate(native.ROOT / "profiles/mutable")), {"views.rs", "corpus.rs"})
        self.assertEqual(set(a4.read_crate(native.ROOT / "profiles/mixed_loans")), {"mixed.rs"})
        files = mixed_loans.sources()
        for name, folder in (("views.rs", "mutable"), ("shared.rs", "borrow")):
            self.assertEqual(files[name], (native.ROOT / "profiles" / folder / "views.rs").read_bytes())
        with patch.object(a4, "read_crate", return_value={"mixed.rs": b"", "views.rs": b"", "corpus.rs": b""}):
            with self.assertRaisesRegex(ValueError, "mutable fixture inventory"):
                mutable_checks.sources(native.ROOT)
            with self.assertRaisesRegex(ValueError, "mixed caller inventory"):
                mixed_loans.sources()

    def test_each_phase_binds_the_actual_inputs_and_controls(self):
        files = mixed_loans.sources()
        row = mixed_loans.measurement(files)
        observations = dict.fromkeys(mixed_loans.PHASES, row)
        mixed_loans.validate(observations)
        self.assertEqual(row["controls"], ["valid", "shared_then_mutable", "mutable_then_shared",
                                           "update_shared", "update_mutable", "mutable_then_mutable"])
        for name in mixed_loans.PHASES:
            with self.assertRaises(ValueError):
                mixed_loans.validate({k: v for k, v in observations.items() if k != name})
            for bad in (dict(routes=[]), dict(controls=row["controls"][:-1]), dict(output="9 3")):
                with self.assertRaises(ValueError):
                    mixed_loans.validate(observations | {name: row | bad})
        for name in files:
            stale = mixed_loans.measurement(files | {name: files[name] + b"\n"})
            with self.assertRaises(ValueError):
                mixed_loans.validate(dict.fromkeys(mixed_loans.PHASES, stale))

    def test_require_the_exact_error_on_the_second_borrow(self):
        def diagnostic(**fields):
            return json.dumps({"$message_type": "diagnostic", "level": "error", **fields}).encode() + b"\n"

        def report(code, line):
            site = dict(file_name="control.rs", is_primary=True, line_start=line)
            return (diagnostic(code=dict(code=code), spans=[site])
                    + diagnostic(message="aborting due to 1 previous error", spans=[]))

        for label in mixed_loans.REJECTIONS:
            code = "E0499" if label in ("mutable_then_mutable", "update_mutable") else "E0502"
            mixed_loans.rejection(1, report(code, 6), label)
            for status, raw in ((0, report(code, 6)), (1, report(code, 5)), (1, report("E0382", 6)),
                                (1, b""), (1, report(code, 6) * 2)):
                with self.assertRaises(ValueError):
                    mixed_loans.rejection(status, raw, label)
        with self.assertRaises(ValueError):
            mixed_loans.rejection(1, report("E0502", 6), "valid")


if __name__ == "__main__":
    unittest.main()
