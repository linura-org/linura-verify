"""Exact nesting boundaries, first faults and independent corpus framing."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence as seq, native  # noqa: E402


def header(depth, offset, size):
    return bytes((3, depth)) + offset.to_bytes(4, "little") + size.to_bytes(2, "little")


def end(tag, depth, offset):
    return bytes((tag, depth)) + offset.to_bytes(4, "little")


class Fields(unittest.TestCase):
    def test_depth_and_empty_payloads(self):
        data = seq.frame(b"") + seq.frame(seq.frame(b""))
        self.assertEqual(seq.observe(0, data), header(0, 0, 0) + header(0, 2, 2) + end(4, 0, 6))
        self.assertEqual(seq.observe(1, data), header(1, 0, 0) + header(1, 2, 2)
                         + header(0, 4, 0) + end(4, 0, 6))
        self.assertEqual(seq.observe(255, b""), end(4, 0, 0))

    def test_truncation_cannot_borrow_a_byte_from_the_next_sibling(self):
        for inner, fault in ((b"\1", 0), (b"\1\0", 2), (b"\xfd\xff", 2), (b"\xfe\xff", 1)):
            data = seq.frame(inner) + seq.frame(b"")
            with self.subTest(inner=inner):
                self.assertEqual(seq.observe(1, data), header(1, 0, len(inner)) + end(fault, 0, 2))
                self.assertEqual(seq.observe(0, data)[-6:], end(4, 0, len(data)))

    def test_first_fault_stops_the_entire_traversal(self):
        data = seq.frame(b"") + seq.frame(seq.frame(b"\xfe\xff")) + b"\1"
        prefix = header(2, 0, 0) + header(2, 2, 4) + header(1, 4, 2)
        self.assertEqual(seq.observe(2, data), prefix + end(1, 0, 6))
        self.assertEqual(seq.observe(2, data, reset=True), prefix + end(1, 0, 0))
        self.assertEqual(seq.observe(2, data, ignore=True), prefix + end(0, 2, 8))
        self.assertEqual(seq.observe(2, data[:-2]), header(2, 0, 0) + end(2, 2, 2))

    def test_cursor_exceeds_the_local_word_limit(self):
        data = seq.frame(b"x" * 65533) + seq.frame(b"")
        self.assertEqual(seq.observe(0, data), header(0, 0, 65533) + header(0, 65535, 0) + end(4, 0, 65537))
        self.assertEqual(seq.observe(0, data + b"\xfe\xff")[-6:], end(1, 0, 65537))

    def test_independent_case_boundaries_and_control_shapes(self):
        data, answer, reset, ignore = seq.corpus()
        pos = 0
        for depth, raw in seq.cases():
            self.assertEqual(data[pos], depth)
            size = int.from_bytes(data[pos+1:pos+5], "big")
            self.assertEqual(data[pos+5:pos+5+size], raw)
            pos += 5 + size
        self.assertEqual(pos, len(data))
        self.assertEqual(len({answer, reset, ignore}), 3)
        source = (native.ROOT / "profiles/parser/sequence.rs").read_bytes()
        self.assertEqual(len({source, *seq.controls(source)}), 3)
        with self.assertRaises(ValueError):
            tuple(seq.controls(source * 2))

    def test_every_phase_requires_the_same_scope_and_exact_counts(self):
        scope = dict(seq.COUNTS, subject="1" * 64, corpus="2" * 64, expected="3" * 64)
        rows = {name: scope for name in seq.PHASES}
        seq.validate(rows)
        for key in rows:
            with self.subTest(key=key), self.assertRaises(ValueError):
                seq.validate({k: v for k, v in rows.items() if k != key})
        for name in scope:
            change = dict(scope, **{name: "a" * 64 if type(scope[name]) is str else True})
            with self.subTest(field=name), self.assertRaises(ValueError):
                seq.validate(rows | {"sequence.controls": change})
        with self.assertRaises(ValueError):
            seq.validate({key: dict(scope, cases=scope["cases"] - 1) for key in rows})


if __name__ == "__main__":
    unittest.main()
