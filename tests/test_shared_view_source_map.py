"""Tests for checked shared-view source correspondence."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import shared_view_source_map as source_map  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PATH = "profiles/borrow/views.rs"


class SharedSourceMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (ROOT / PATH).read_bytes()
        cls.record = source_map.map_source(PATH, cls.data)

    def test_exact_inventory_and_ordered_operations(self):
        self.assertEqual(self.record["format"], source_map.FORMAT)
        self.assertEqual(len(self.record["spans"]), 10)
        self.assertTrue(source_map.validate(self.record, PATH, self.data))

    def test_mutations_invalidate_the_source_map(self):
        for changed in source_map.mutations(self.data):
            with self.assertRaisesRegex(ValueError, "source occurrence|checked|stale"):
                source_map.validate(self.record, PATH, changed)

    def test_wrong_path_and_non_utf8_fail(self):
        with self.assertRaises(ValueError):
            source_map.map_source("profiles/mutable/views.rs", self.data)
        with self.assertRaises(ValueError):
            source_map.map_source(PATH, bytearray(self.data))
        with self.assertRaises(ValueError):
            source_map.map_source(PATH, self.data + b"\r")


if __name__ == "__main__":
    unittest.main()

