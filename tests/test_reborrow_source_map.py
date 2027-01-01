"""Adversarial source-to-model checks for the scoped reborrow implementation."""

from pathlib import Path
import json
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import reborrow_source_map as mapping  # noqa: E402


class ReborrowSourceMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.path = cls.root / mapping.PROFILE
        if cls.path.is_file():
            cls.source = cls.path.read_bytes()
        else:
            cls.source = (b"#![forbid(unsafe_code)]\n"
                          b"pub struct Loan<'a>(&'a [u8]);\n"
                          b"pub fn acquire(owner: &[u8], start: usize, count: usize) -> Option<Loan<'_>> { let end = start.checked_add(count)?; owner.get(start..end).map(Loan) }\n"
                          b"impl Loan<'_> { pub fn subloan(&self, start: usize, count: usize) -> Option<Loan<'_>> { acquire(self.0, start, count) } pub fn read(&self, index: usize) -> Option<u8> { self.0.get(index).copied() } pub fn release(self) {} }\n"
                          b"pub fn update(owner: &mut [u8], index: usize, value: u8) -> bool { if let Some(slot) = owner.get_mut(index) { *slot = value; true } else { false } }\n")

    def test_real_source_binds_all_scoped_obligations(self):
        report = mapping.map_source(mapping.PROFILE, self.source)
        self.assertEqual(report["format"], mapping.FORMAT)
        self.assertEqual(tuple(report["methods"]), mapping.METHODS)
        self.assertEqual(len(report["obligations"]), 5)

    def test_each_contract_mutation_is_rejected(self):
        for changed in mapping.controls(self.source):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    mapping.map_source(mapping.PROFILE, changed)

    def test_cli_reads_the_real_profile_when_available(self):
        if not self.path.is_file():
            self.skipTest("repository profile unavailable in scheduled checkout")
        result = subprocess.run([sys.executable, "-I", "-B", "-c",
                                 "from tools import reborrow_source_map as m; import json; from pathlib import Path; print(json.dumps(m.repository_map('.'), sort_keys=True))"],
                                cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["source"], mapping.map_source(mapping.PROFILE, self.source)["source"])


if __name__ == "__main__":
    unittest.main()
