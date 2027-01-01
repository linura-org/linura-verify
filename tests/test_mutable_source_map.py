"""Tests for checked mutable-lease source correspondence."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import mutable_source_map as source_map  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
PATH = "profiles/mutable/views.rs"


class MutableSourceMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (ROOT / PATH).read_bytes()
        cls.record = source_map.map_source(PATH, cls.data)

    def test_exact_inventory_and_ordered_guards(self):
        self.assertEqual(self.record["format"], source_map.FORMAT)
        self.assertEqual(self.record["path"], PATH)
        self.assertEqual(len(self.record["spans"]), 11)
        labels = [row[0] for row in self.record["spans"]]
        self.assertEqual(labels, [name for name, _ in source_map._NEEDLES])
        self.assertTrue(source_map.validate(self.record, PATH, self.data))

    def test_mutations_invalidate_the_source_map(self):
        for changed in source_map.mutations(self.data):
            with self.assertRaisesRegex(ValueError, "source occurrence|ordered"):
                source_map.validate(self.record, PATH, changed)

    def test_wrong_path_bytes_and_duplicate_sites_fail(self):
        with self.assertRaises(ValueError):
            source_map.map_source("profiles/borrow/views.rs", self.data)
        with self.assertRaises(ValueError):
            source_map.map_source(PATH, bytearray(self.data))
        changed = self.data.replace(b"pub fn read", b"pub fn read", 1) + b"\r"
        with self.assertRaises(ValueError):
            source_map.map_source(PATH, changed)


if __name__ == "__main__":
    unittest.main()

