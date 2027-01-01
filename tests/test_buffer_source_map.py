"""Controls for the real const-generic fixed-buffer source mapping."""

from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffer_source_map as mapping  # noqa: E402


class BufferSourceMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.path = cls.root / mapping.PROFILE
        cls.source = cls.path.read_bytes()

    def test_real_profile_has_all_four_mapped_obligations(self):
        report = mapping.map_source(mapping.PROFILE, self.source)
        self.assertEqual(report["format"], mapping.FORMAT)
        self.assertEqual(tuple(report["methods"]), mapping.METHODS)
        self.assertEqual(report["obligations"], ("initialized-array", "private-length", "bounded-view",
                                                  "checked-read", "unchanged-full-push"))
        self.assertTrue(all(row["end"] > row["start"] for row in report["methods"].values()))

    def test_each_mutation_changes_or_rejects_the_mapping(self):
        original = mapping.map_source(mapping.PROFILE, self.source)
        for changed in mapping.controls(self.source):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    mapping.map_source(mapping.PROFILE, changed)
                self.assertNotEqual(original["source"], mapping.sha256(changed).hexdigest())

    def test_path_and_unsafe_controls_fail_closed(self):
        with self.assertRaises(ValueError):
            mapping.map_source("other.rs", self.source)
        with self.assertRaises(ValueError):
            mapping.map_source(mapping.PROFILE, self.source.replace(b"forbid(unsafe_code)", b"allow(unsafe_code)"))
        with self.assertRaises(ValueError):
            mapping.map_source(mapping.PROFILE, self.source.replace(b"bytes: [u8; N]", b"bytes: [u16; N]"))

    def test_nonprivate_state_and_reordered_effects_are_not_accepted(self):
        old = b"self.bytes[self.len] = value;\n        self.len += 1;"
        for code in (self.source.replace(b"len: usize", b"pub len: usize"),
                     self.source.replace(old, b"self.len += 1;\n        self.bytes[self.len] = value;"),
                     self.source.replace(b"if self.len", b"/* if self.len */ if self.len"),
                     self.source.replace(b"Ok(())", b"self.len += 0; Ok(())"),
                     self.source + b"\npub fn get() {}"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                mapping.map_source(mapping.PROFILE, code)

    def test_program_and_spans_come_from_the_same_tokens(self):
        for raw in (self.source, self.source.replace(b"index", b"idx").replace(b"\n", b"\r\n")):
            method, spans = mapping.project(raw)
            self.assertEqual(method["program"], mapping.buffer_program.Parser(raw).extract())
            self.assertEqual(spans, mapping.map_source(mapping.PROFILE, raw)["methods"])
            last = 0
            for name, row in spans.items():
                self.assertGreater(row["start"], last)
                last = row["end"]
                part = raw[row["start"]:last]
                self.assertTrue(part.startswith(b"pub ") and part.endswith(b"}"))
                self.assertIn(b"fn " + name.encode() + b"(", part)
                self.assertEqual(mapping.sha256(part).hexdigest(), row["bytes"])

    def test_guard_and_index_mutations_reach_the_decision_packet(self):
        codes, packet, answers, details = mapping.prepare(self.source, "b" * 64)
        methods = json.loads(packet)
        self.assertEqual(json.loads(answers), [True, True, False, False, False, False])
        self.assertEqual(methods[1]["guard"], dict(inclusive=False, bound="length"))
        self.assertTrue(methods[2]["guard"]["inclusive"])
        self.assertEqual(methods[3]["guard"]["bound"], "capacity")
        self.assertEqual(methods[4]["program"]["fixedIndex"], 0)
        self.assertIsNone(methods[5]["guard"])
        self.assertFalse(methods[5]["program"]["throughView"])
        self.assertEqual(details["accepted"], 2)
        for old, new in ((b"if index", b"if other"), (b"[index]", b"[other]"),
                         (b"index <", b"index >"), (b"else { None }", b"else { Some(0) }")):
            with self.assertRaises(ValueError):
                mapping.project(codes[1].replace(old, new))
        with self.assertRaises(ValueError):
            mapping.buffer_program.Parser(codes[1]).extract()

    def test_redirected_or_missing_inputs_do_not_use_a_fallback(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                mapping.report(root)
            (root / "profiles").symlink_to(self.root / "profiles", target_is_directory=True)
            with self.assertRaises(ValueError):
                mapping.report(root)

    def test_report_is_diagnostic_and_cli_reads_repository(self):
        root = self.root
        report = mapping.report(root)
        self.assertTrue(report["diagnostic_only"])
        result = subprocess.run([sys.executable, "-I", "-B", mapping.__file__, str(root)],
                                check=True, capture_output=True, text=True, timeout=15)
        self.assertEqual(json.loads(result.stdout), json.loads(json.dumps(report)))
        self.assertEqual(mapping.report(root), deepcopy(report))
