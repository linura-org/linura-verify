"""Tests for checked shared-view source correspondence."""

import json
from pathlib import Path
from unittest.mock import patch
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import r0, shared_view_source_map as source_map, shared_views, view_program  # noqa: E402
from tools.evidence import canonical  # noqa: E402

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

    def test_exact_input_guard_only_receives_real_files(self):
        files, paths, data, expected, scope = shared_views.campaign(ROOT)
        self.assertIn("tools/shared_view_source_map.py", paths)
        self.assertIn("tools/view_program.py", paths)
        for name, blob in paths.items():
            self.assertEqual((ROOT / name).read_bytes(), blob)
        self.assertEqual(self.data, files["views.rs"])
        self.assertEqual((data, expected), shared_views.corpus())
        with patch.object(source_map, "map_source", return_value=self.record | {"spans": []}):
            self.assertNotEqual(scope["subject"], shared_views.measurement(ROOT)["subject"])

    def test_locations_follow_parsed_operations_and_actual_arguments(self):
        record = json.loads(canonical(self.record))
        self.assertTrue(source_map.validate(record, PATH, self.data))
        for (label, line, column), (key, needle) in zip(record["spans"], source_map._NEEDLES, strict=True):
            self.assertEqual(label, key)
            self.assertTrue(self.data.splitlines()[line-1][column-1:].startswith(needle.encode()))
        for start, end in record["indices"]:
            self.assertEqual(self.data[start:end], b"index")
        record["indices"][0][0] += 1
        with self.assertRaisesRegex(ValueError, "stale"):
            source_map.validate(record, PATH, self.data)
        record = json.loads(canonical(self.record))
        record["spans"][0][2] = True
        with self.assertRaisesRegex(ValueError, "stale"):
            source_map.validate(record, PATH, self.data)
        # Changing a doc comment can shift both operands. Its embedded
        # lookalikes must never be treated as the real operands.
        prefix = b"/// .get(index) get_mut(index)\n    "
        shifted = self.data.replace(b"///", prefix + b"///", 1)
        self.assertEqual(source_map.coupled(shifted), source_map.coupled(self.data).replace(b"///", prefix + b"///", 1))

    def test_semantically_changed_sites_and_unbounded_source_fail(self):
        for changed in (
            self.data + b"\xff", self.data[:-1], self.data * 2, b"x" * (r0.MAX_SOURCE + 1),
            self.data.replace(b".get(index)", b".get(0)"),
            self.data.replace(b"get_mut(index)", b"get_mut(0)"),
            self.data.replace(b"self.0.get", b"self.0.get_unchecked"),
            self.data.replace(b"self.0, start, count", b"self.0, outside, count"),
            self.data.replace(b"update(", b"other(") + b"/// pub fn update(\n",
            source_map.coupled(self.data),
        ):
            with self.subTest(length=len(changed)), self.assertRaises(ValueError):
                source_map.map_source(PATH, changed)

    def test_coupled_control_changes_both_actual_indices_and_no_other_field(self):
        altered = source_map.coupled(self.data)
        self.assertEqual(altered, self.data.replace(b".get(index)", b".get(0)").replace(b"get_mut(index)", b"get_mut(0)"))
        self.assertEqual(view_program.Parser(altered).extract(),
                         self.record["program"] | {"indexedRead": False, "indexedWrite": False})
        self.assertEqual(list(view_program.trials(self.data))[-1], (altered, False))


if __name__ == "__main__":
    unittest.main()
