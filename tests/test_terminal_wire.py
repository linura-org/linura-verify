"""A12 terminal record controls and exact pattern subject binding."""

from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence, native, result_patterns, terminal_wire as wire  # noqa: E402


class Terminal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files, _, subject = field_sequence.subject_inputs(native.ROOT)
        cls.source = files["repeated.rs"]
        _, packet, decisions, _, cls.patterns = result_patterns.prepare(files, subject)
        cls.data, cls.answers, _, cls.runs, cls.details = wire.prepare(files, cls.patterns, packet, decisions)

    def test_scanner_matrix_and_noninterference(self):
        matrix, (encodings, accepted) = json.loads(self.answers)
        self.assertEqual(len(matrix), 270)
        self.assertTrue(all(len(row) == 8 and not any(row[1:]) for row in matrix))
        self.assertEqual(sum(row[0] for row in matrix), 27)
        self.assertEqual(self.details["mismatches"], [0, 2372, 11847])
        self.assertEqual(self.runs[0][1], field_sequence.corpus()[1])
        self.assertEqual(accepted, [False] * 6 + [True, True])
        self.assertEqual(len(encodings), 6)
        self.assertEqual(encodings[3][0], [2, 17, 120, 86, 52, 18])
        self.assertEqual(encodings[3][2], [2, 17, 18, 52, 86, 120])
        self.assertEqual(encodings[3][4], [17, 2, 120, 86, 52, 18])
        self.assertEqual(encodings[4][0], [4, 0, 255, 255, 255, 255])
        self.assertIsNone(encodings[5][0])
        self.assertEqual(encodings[5][1], [2, 9, 0, 0, 0, 0])

    def test_all_writers_and_no_unreviewed_dispatch(self):
        choices = list(product((True, False), repeat=3))
        writers = json.loads(self.data)["writers"]
        self.assertEqual(len(writers), len(choices))
        for writer, (first, little, checked) in zip(writers, choices, strict=True):
            self.assertEqual(writer, dict(tagFirst=first, little=little, checked=checked))
        self.assertEqual(next(wire.programs(self.source))[2], self.source)
        for before, after in ((b"terminal(report.end)", b"terminal(Ok(0))"),
                              (b"to_le_bytes()", b"to_be_bytes()"),
                              (b"let (tag, level, cursor)", b"let (level, tag, cursor)")):
            changed = self.source.replace(before, after)
            self.assertNotEqual(changed, self.source)
            with self.assertRaisesRegex(ValueError, "unreviewed result caller"):
                list(wire.programs(changed))

    def test_no_unknown_operations_or_extra_writes(self):
        valid = wire.expression(True, True, True)
        for body in (valid.replace(b"cursor", b"view.offset"), valid.replace(b"level", b"tag"),
                     valid.replace(b"unwrap()", b"unwrap_or(0)"), valid + b"out.clear();",
                     valid.replace(b"u32", b"u16"), valid.replace(b"to_le_bytes", b"to_ne_bytes")):
            with self.assertRaisesRegex(ValueError, "unsupported terminal writer"):
                wire.project(body)

    def test_each_control_preserves_every_prior_field(self):
        fields = bytes(range(16))
        record = fields + bytes((1, 25, 4, 3, 2, 1))
        for flags in product((True, False), repeat=3):
            changed, mismatches = wire.changed([record], flags)
            self.assertEqual(changed[:-6], fields)
            self.assertEqual(mismatches, int(not all(flags[:2])))

    def test_exact_paired_measurements(self):
        observed = {wire.PHASE: self.details, result_patterns.PHASE: self.patterns}
        wire.validate(observed)
        for key in observed:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "unbound terminal"):
                wire.validate(observed | {key: observed[key] | {"projection": "0" * 64}})
        with self.assertRaisesRegex(ValueError, "unbound terminal"):
            wire.validate(observed | {wire.PHASE: self.details | {"accepted": True}})


if __name__ == "__main__":
    unittest.main()
