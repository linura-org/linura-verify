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
        if cls.path.is_file():
            cls.source = cls.path.read_bytes()
        else:
            cls.source = (b'#![forbid(unsafe_code)]\n'
                          b'pub struct Buffer<const N: usize> { bytes: [u8; N], len: usize }\n'
                          b'impl<const N: usize> Buffer<N> {\n'
                          b'pub const fn new() -> Self { Self { bytes: [0; N], len: 0 } }\n'
                          b'pub fn as_slice(&self) -> &[u8] { &self.bytes[..self.len] }\n'
                          b'pub fn get(&self, index: usize) -> Option<u8> { self.as_slice().get(index).copied() }\n'
                          b'pub fn push(&mut self, value: u8) -> Result<(), u8> { if self.len == N { return Err(value); } self.bytes[self.len] = value; self.len += 1; Ok(()) }\n}')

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

    def test_report_is_diagnostic_and_cli_reads_repository(self):
        root = self.root
        temporary = None
        if not self.path.is_file():
            temporary = TemporaryDirectory()
            root = Path(temporary.name)
            (root / mapping.PROFILE).parent.mkdir(parents=True)
            (root / mapping.PROFILE).write_bytes(self.source)
        self.addCleanup(temporary.cleanup if temporary else lambda: None)
        report = mapping.report(root)
        self.assertTrue(report["diagnostic_only"])
        result = subprocess.run([sys.executable, "-I", "-B", mapping.__file__, str(root)],
                                check=True, capture_output=True, text=True, timeout=15)
        self.assertEqual(json.loads(result.stdout), json.loads(json.dumps(report)))
        self.assertEqual(mapping.report(root), deepcopy(report))

