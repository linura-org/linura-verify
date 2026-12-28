"""Build contract checks that run even on a Python-only host."""

from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import native  # noqa: E402


class BuildTests(unittest.TestCase):
    def test_release_pins(self):
        native.pins()

    def test_documented_digest(self):
        # Derive the byte stream independently of both driver code and Python fixtures.
        data = bytes(value for a in range(256) for b in range(256)
                     for value in (min(255, a + b), max(0, a - b)))
        guide = (ROOT / "docs/engineering.md").read_text(encoding="utf-8")
        self.assertIn(sha256(data).hexdigest(), guide)
        native.check_corpus("Python formulas", data)

    def test_output_length(self):
        for length in (0, 131071, 131073):
            with self.assertRaisesRegex(ValueError, "expected 131072"):
                native.check_corpus("fixture", bytes(length))

    def test_first_difference(self):
        data = bytearray(131072)
        data[0] = 1
        with self.assertRaisesRegex(ValueError, r"credit\(0, 0\) returned 1, expected 0"):
            native.check_corpus("fixture", data)

    def test_second_operation(self):
        data = bytearray(131072)
        data[1] = 1
        with self.assertRaisesRegex(ValueError, r"remaining\(0, 0\) returned 1, expected 0"):
            native.check_corpus("fixture", data)

    def test_workspace_boundary(self):
        package = {"name": "arithmetic-fixtures", "edition": "2024", "publish": [],
                   "source": None, "dependencies": [], "targets": [{"kind": ["bin"]}]}
        native.check_workspace({"packages": [package]})
        for patch in ({"dependencies": ["other"]}, {"edition": "2021"}, {"publish": None},
                      {"targets": [{"kind": ["bin"]}, {"kind": ["custom-build"]}]}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                native.check_workspace({"packages": [dict(package, **patch)]})
