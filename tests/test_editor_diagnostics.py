"""Adversarial tests for host-independent editor diagnostics."""

import unittest

from tools import editor_diagnostics as diagnostics
from tools import extract, r0


class EditorDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.source = b"fn start(a:u8) { \n  \xf0\x9f\x98\x80\n}\n"
        self.error = {
            "format": "linura-verify.extraction-error/v1",
            "profile": "A4/v1",
            "stage": "extract",
            "reason": "UNSUPPORTED",
            "file": "lib.rs",
            "offset": 20,
            "detail": "unsupported expression",
        }

    def test_existing_extractor_error_is_publishable(self):
        error = r0.SourceError("lib.rs: unresolved direct call", 4,
                               kind="UNSUPPORTED", entry="lib.rs")
        report = extract.diagnostic("A4/v1", "extract", error)
        result = diagnostics.publish(report, {"lib.rs": b"abcd"})
        self.assertEqual(result["diagnostics"][0]["severity"], 2)
        self.assertEqual(result["diagnostics"][0]["code"], "UNSUPPORTED")

    def test_utf16_position_is_host_independent(self):
        result = diagnostics.publish(self.error, {"lib.rs": self.source})
        position = result["diagnostics"][0]["range"]["start"]
        self.assertEqual(position, {"line": 1, "character": 2})

    def test_missing_source_location_is_not_fabricated(self):
        report = {
            "format": "linura-verify.extraction-error/v1",
            "profile": "A4/v1", "stage": "read", "reason": "INCONCLUSIVE",
            "detail": "could not obtain a stable source inventory",
        }
        result = diagnostics.publish(report, {})
        self.assertEqual(result["diagnostics"][0]["range"]["start"],
                         {"line": 0, "character": 0})
        self.assertTrue(result["partial"])

    def test_host_paths_and_source_mismatch_are_rejected(self):
        for report in (
            dict(self.error, file="/tmp/lib.rs"),
            dict(self.error, file="../lib.rs"),
            dict(self.error, offset=len(self.source) + 1),
        ):
            with self.subTest(report=report), self.assertRaises(ValueError):
                diagnostics.publish(report, {"lib.rs": self.source})
        with self.assertRaisesRegex(ValueError, "inventory"):
            diagnostics.publish(self.error, {"lib.rs": self.source, "other.rs": b""})

    def test_utf8_split_offsets_are_rejected(self):
        report = dict(self.error, offset=21)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            diagnostics.publish(report, {"lib.rs": self.source})

    def test_status_and_profile_are_strict(self):
        for change in ({"reason": "ACCEPTED"}, {"profile": "R7/v1"},
                       {"stage": "done"}, {"detail": ""}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                diagnostics.publish(dict(self.error, **change), {"lib.rs": self.source})

    def test_canonical_envelope_round_trip_and_unknown_fields(self):
        encoded = diagnostics.encode(self.error, {"lib.rs": self.source})
        self.assertEqual(diagnostics.decode(encoded)["format"], diagnostics.FORMAT)
        with self.assertRaises(ValueError):
            diagnostics.decode(encoded.replace(b'"partial":false', b'"partial":false,"extra":1'))

    def test_noncanonical_and_duplicate_json_are_rejected(self):
        encoded = diagnostics.encode(self.error, {"lib.rs": self.source})
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            diagnostics.decode(encoded.replace(b',\"profile\":\"A4/v1\"',
                                               b', \"profile\":\"A4/v1\"'))
        with self.assertRaisesRegex(ValueError, "invalid editor diagnostic JSON"):
            diagnostics.decode(encoded.replace(b'"format":', b'"format":"x","format":', 1))


if __name__ == "__main__":
    unittest.main()
