"""Tests for checked mutable-lease source correspondence."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import mutable_checks, mutable_source_map as source_map, pair_program  # noqa: E402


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
        changed = self.data + b"\r"
        with self.assertRaises(ValueError):
            source_map.map_source(PATH, changed)

    def test_exact_source_not_decoys_or_unchecked_method_bodies(self):
        for changed in (
            self.data + source_map._NEEDLES[0][1].encode() + b"\n",
            self.data.replace(b"if x <= c", b"if x < c"),
            self.data.replace(b"*slot = value;", b"*slot = value ^ 1;"),
            self.data.replace(b"if b == 0", b"if b != 0 /* (Some(_), Some(end)) if b == 0 => */"),
            self.data.replace(b"if b == 0", b"if d == 0", 1),
            self.data[:-1], self.data + b"\xff", b"x" * (source_map.r0.MAX_SOURCE + 1),
        ):
            with self.subTest(length=len(changed)), self.assertRaises(ValueError):
                source_map.map_source(PATH, changed)
        for old, new in source_map.EFFECTS.values():
            self.assertEqual(self.data.count(old), 1)
            with self.assertRaises(ValueError):
                source_map.map_source(PATH, self.data.replace(old, new))

    def test_consumer_binds_exact_record_and_rejects_stale_coordinates(self):
        inputs = mutable_checks.sources(ROOT)
        record = json.loads(inputs["mutable_source_map"])
        self.assertTrue(source_map.validate(record, PATH, inputs["views.rs"]))
        self.assertEqual(record["source_sha256"], pair_program.REVIEWED)
        for label, line, column in record["spans"]:
            start = self.data.splitlines()[line-1][column-1:]
            self.assertTrue(start.startswith(dict(source_map._NEEDLES)[label].encode()))
        record["spans"][0][2] = True
        with self.assertRaisesRegex(ValueError, "stale"):
            source_map.validate(record, PATH, self.data)
        record["spans"][0][2] = 3
        with self.assertRaisesRegex(ValueError, "stale"):
            source_map.validate(record, PATH, self.data)

    def test_byte_effects_are_distinct_with_identical_selection_masks(self):
        data, expected = mutable_checks.corpus()
        rows = source_map.effect_rows(data, expected)
        self.assertEqual(len(rows), 40)
        self.assertEqual(set(source_map.EFFECTS), {"read", "write", "forward", "reverse"})
        self.assertEqual({key[-1] for key in rows}, {0, 1})
        for kind, count in (("read", 40), ("write", 40), ("forward", 20), ("reverse", 20)):
            transcript = source_map.prediction(kind, rows)
            offset = changed = 0
            for key, original in rows.items():
                self.assertEqual(pair_program.sequential(*key[:5]), 3)
                current = transcript[offset:offset+len(original)]
                self.assertEqual(current[0:4:2], b"\x02\x02")
                self.assertEqual(current[4:10:5], b"\x01\x01")
                changed += current != original
                offset += len(current)
            self.assertEqual((offset, changed), (len(transcript), count))
        for bad_data, bad_rows in ((data[:-7], expected), (data, expected[:-1])):
            with self.assertRaises(ValueError):
                source_map.effect_rows(bad_data, bad_rows)
        row = mutable_checks.measurement(mutable_checks.sources(ROOT), data, expected)
        self.assertEqual(row["singleton_cases"], 40)
        self.assertEqual(row["effects"], list(source_map.EFFECTS))
        observed = dict.fromkeys(mutable_checks.PHASES, row)
        observed["mutable.controls"] = row | {"effects": row["effects"][:-1]}
        with self.assertRaisesRegex(ValueError, "incomplete mutable"):
            mutable_checks.validate(observed)


if __name__ == "__main__":
    unittest.main()
