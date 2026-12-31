"""Adversarial tests for host-independent editor diagnostics."""

from copy import deepcopy
from hashlib import sha256
import io
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import editor_diagnostics as diagnostics  # noqa: E402
from tools import a4, evidence, extract, native, r0  # noqa: E402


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
        self.assertNotIn("range", result["diagnostics"][0])
        self.assertFalse({"file", "offset", "sha256"} & result.keys())
        self.assertEqual(diagnostics.decode(evidence.canonical(result), sources={}), result)
        self.assertTrue(result["partial"])

    def test_host_paths_and_source_mismatch_are_rejected(self):
        for report in (
            dict(self.error, file="/tmp/lib.rs"),
            dict(self.error, file="../lib.rs"),
            dict(self.error, file="mod//lib.rs"),
            dict(self.error, file="x-y.rs"),
            dict(self.error, file="a/" * 17 + "lib.rs"),
            dict(self.error, offset=False),
            dict(self.error, offset=-1),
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
                       {"stage": "done"}, {"stage": "read"}, {"detail": ""},
                       {"stage": []}, {"reason": []}, {"file": []}, {"profile": []}):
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

    def test_supplementary_character_and_line_endings_at_eof(self):
        for newline in ("\r\n", "\n", "\r"):
            data = ("first" + newline + "é😀\t").encode()
            report = dict(self.error, offset=len(data))
            doc = {"lib.rs": data}
            result = diagnostics.decode(diagnostics.encode(report, doc), sources=doc)
            point = dict(line=1, character=4)
            self.assertEqual(result["diagnostics"][0]["range"], dict(start=point, end=point))
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            diagnostics.publish(dict(self.error, offset=3), {"lib.rs": b"\xffxx"})

    def test_source_revision_including_suffix_binds_position(self):
        data = diagnostics.encode(self.error, {"lib.rs": self.source})
        for sources in ({"other.rs": self.source}, {"lib.rs": self.source + b"\n"}):
            with self.assertRaises(ValueError):
                diagnostics.decode(data, sources=sources)
        result = diagnostics.decode(data)
        self.assertEqual(result["sha256"], sha256(self.source).hexdigest())
        self.assertEqual(result["offset"], 20)
        for key in ("start", "end"):
            result["diagnostics"][0]["range"][key]["character"] = 1
        with self.assertRaisesRegex(ValueError, "stale"):
            diagnostics.decode(evidence.canonical(result), sources={"lib.rs": self.source})

    def test_detail_never_becomes_a_free_form_message(self):
        sources = {"lib.rs": self.source}
        for detail in ("/home/example/hidden", "fn secret()", "wrong arguments for private"):
            raw = diagnostics.encode(dict(self.error, detail=detail), sources)
            self.assertNotIn(detail.encode(), raw)
            self.assertEqual(diagnostics.decode(raw)["diagnostics"][0]["message"],
                             "unsupported Rust construct")

    def test_reject_inconsistent_and_unsafe_canonical_fields(self):
        valid = diagnostics.publish(self.error, {"lib.rs": self.source})
        for change in (dict(profile="R7/v1"), dict(profile=[]), dict(stage="read"),
                       dict(partial=0), dict(partial=True), dict(file="/tmp/lib.rs"),
                       dict(sha256="x" * 64), dict(offset=True), dict(offset=1),
                       dict(diagnostics=[]), dict(diagnostics=[None]),
                       dict(diagnostics=valid["diagnostics"] * 2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                diagnostics.decode(evidence.canonical(dict(valid, **change)))
        for change in (dict(severity=True), dict(severity=1), dict(extra=1), dict(code="ACCEPTED"),
                       dict(source="other"), dict(code=[]), dict(message="/tmp/secret"), dict(range=[])):
            value = deepcopy(valid)
            value["diagnostics"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                diagnostics.decode(evidence.canonical(value))
        for end in ("start", "end"):
            for change in (dict(character=False), dict(line=1.0), dict(line=-1), dict(line=0),
                           dict(character=100), dict(unknown=0)):
                value = diagnostics.decode(evidence.canonical(valid))
                value["diagnostics"][0]["range"][end] = dict(line=1, character=2)
                value["diagnostics"][0]["range"][end].update(change)
                with self.subTest(end=end, change=change), self.assertRaises(ValueError):
                    diagnostics.decode(evidence.canonical(value))

    def test_limits_apply_before_json_and_position_decoding(self):
        encoded = diagnostics.encode(self.error, {"lib.rs": self.source})
        for data in (encoded[:-1], encoded + b"\n", b"[" * 1500 + b"]" * 1500 + b"\n",
                     b"x" * diagnostics.MAX_RECORD + b"\n", encoded.replace(b"20", b"NaN", 1),
                     encoded.replace(b'"code":', b'"code":"INVALID","code":')):
            with self.assertRaises(ValueError):
                diagnostics.decode(data)
        with self.assertRaises(ValueError):
            diagnostics.publish(self.error, {"lib.rs": b"x" * (r0.MAX_SOURCE + 1)})


class EditorCLI(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.lib = self.root / "lib.rs"
        self.lib.write_bytes(b"pub fn run(a:u8,b:u8)->u8 { a }")

    def inspect(self, profile):
        return subprocess.run([sys.executable, "-I", "-B", native.ROOT / "tools/extract.py",
                               self.root, "--entry", "run", "--profile", profile, "--diagnostics", "editor"],
                              capture_output=True, timeout=10)

    def rejected(self, profile, sources):
        result = self.inspect(profile)
        self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
        self.assertNotIn(str(self.root).encode(), result.stderr)
        row = diagnostics.decode(result.stderr, sources=sources)
        self.assertEqual(row["profile"], profile.upper() + "/v1")
        return row

    def test_success_preserves_graph_bytes_in_each_profile(self):
        for name, profile in extract.PROFILES.items():
            result = self.inspect(name)
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            self.assertEqual(result.stdout, evidence.canonical(profile.extract(a4.read_crate(self.root), ["run"])))

    def test_disconnected_nested_file_with_astral_comment_in_each_profile(self):
        self.lib.write_bytes(b"mod extra;" + self.lib.read_bytes())
        (self.root / "extra").mkdir()
        data = "// π\r\n/*😀*/fn other(a:u8,b:u8)->u8 { hidden(a,b) }".encode()
        (self.root / "extra/mod.rs").write_bytes(data)
        for name in ("a4", "a5", "a6"):
            report = self.rejected(name, {"extra/mod.rs": data})
            self.assertEqual((report["file"], report["offset"]), ("extra/mod.rs", data.index(b"hidden")))
            item = report["diagnostics"][0]
            self.assertEqual(item["range"]["start"], dict(line=1, character=32))
            self.assertEqual((item["code"], item["message"]), ("UNSUPPORTED", "unresolved direct call"))
            self.assertNotIn("hidden", str(report))

    def test_invalid_utf8_limit_wrong_argument_and_eof(self):
        for profile, data, code, offset, message in (
            ("a4", b"// \xff", "INVALID", 3, "invalid UTF-8"),
            ("a5", b"fn run() { private(1u8) } fn private() {}", "INVALID", 11,
             "wrong arguments for direct call"),
            ("a6", b"fn " + b"a" * 65, "INCONCLUSIVE", 3, "identifier limit"),
            ("a5", b"fn run(", "UNSUPPORTED", 7, "unsupported Rust construct"),
        ):
            with self.subTest(profile=profile, message=message):
                self.lib.write_bytes(data)
                result = self.rejected(profile, {"lib.rs": data})
                item = result["diagnostics"][0]
                self.assertEqual((result["offset"], result["partial"]), (offset, code == "INCONCLUSIVE"))
                self.assertEqual((item["code"], item["message"]), (code, message))
                self.assertNotIn("private", str(result))

    def test_unlocated_read_and_extract_errors(self):
        for data, stage, code in ((b"x" * (r0.MAX_SOURCE + 1), "read", "INCONCLUSIVE"),
                                  (b"fn other(){}", "extract", "INVALID")):
            self.lib.write_bytes(data)
            row = self.rejected("a5", {})
            self.assertEqual((row["stage"], row["diagnostics"][0]["code"]), (stage, code))
            self.assertNotIn("range", row["diagnostics"][0])

    def test_changed_inventory_and_no_reread_to_locate_failure(self):
        original = a4.read_crate(self.root)
        for reads, stage in (([original, {}], "recheck"), ([{"lib.rs": b"/*"}], "extract")):
            with patch.object(a4, "read_crate", side_effect=reads) as reader, \
                    patch.object(sys, "stderr") as err, patch.object(sys, "stdout") as out, \
                    self.assertRaises(SystemExit) as caught:
                err.buffer = io.BytesIO()
                extract.main([str(self.root), "--entry", "run", "--diagnostics", "editor"])
            self.assertEqual((caught.exception.code, reader.call_count), (1, len(reads)))
            out.buffer.write.assert_not_called()
            row = diagnostics.decode(err.buffer.getvalue(), sources=reads[0] if stage == "extract" else {})
            self.assertEqual(row["stage"], stage)


if __name__ == "__main__":
    unittest.main()
