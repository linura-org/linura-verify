"""Role resolution and ordered effects of the repeated-field scanner."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence, native, r0, sequence_program as adapter  # noqa: E402

FILES, INPUTS, SUBJECT = field_sequence.subject_inputs(native.ROOT)
SOURCE = FILES["sequence.rs"]


def extract(code):
    return adapter.Parser(code).extract()


class SequenceProgram(unittest.TestCase):
    def test_scanner_uses_original_coordinates_and_disjoint_views(self):
        actual = extract(SOURCE)
        self.assertEqual(actual, dict(initial=0, faultAt=None, emitAt=None, emitPayload=True,
                                      guard="positive", childPayload=True, childOffset=2, decrement=1, propagate=True,
                                      advanceConsumed=True, takeRest=True, exitAt=None))
        renamed = SOURCE.replace(b"base", b"position").replace(b"data", b"remaining")
        self.assertEqual(extract(renamed), actual)
        self.assertEqual(extract(renamed.replace(b"\n", b"\r\n")), actual)
        self.assertEqual(extract(renamed.split(b"#[cfg(test)]")[0]), actual)

    def test_each_control_changes_a_distinct_effect(self):
        codes, packet, expected, scope = adapter.prepare(SOURCE, SUBJECT)
        self.assertEqual(len(set(codes)), 15)
        programs = json.loads(packet)
        answers = json.loads(expected)
        self.assertEqual(answers, [True] * 3 + [False] * 12)
        self.assertEqual(programs[1], programs[0] | {"guard": "nonzero"})
        self.assertEqual(programs[2], programs[0])
        self.assertIn(programs[0] | {"guard": "zero"}, programs[3:])
        self.assertNotIn(programs[1], programs[3:])
        self.assertEqual((scope["accepted"], scope["refused"]), (3, 12))
        changed = []
        for candidate in programs[3:]:
            delta = [k for k in candidate if candidate[k] != programs[0][k]]
            self.assertEqual(len(delta), 1)
            changed.extend(delta)
        self.assertEqual(sorted(changed), sorted(programs[0]))
        self.assertEqual(codes[3:5], tuple(field_sequence.controls(SOURCE)))

    def test_renamed_loop_preserves_conditional_descent(self):
        source = SOURCE.replace(b"base", b"position").replace(b"data", b"remaining")
        explicit = source.replace(b"position +=", b"position = position +")
        for op, guard in ((b">", "positive"), (b"!=", "nonzero"), (b"==", "zero")):
            code = explicit.replace(b"depth > 0", b"depth " + op + b" 0")
            self.assertEqual(extract(code), extract(SOURCE) | {"guard": guard})
        for expr in (b"depth > 1", b"depth == depth", b"0 == depth"):
            with self.assertRaises(r0.SourceError):
                extract(explicit.replace(b"depth > 0", expr))

    def test_unsupported_syntax_and_partial_branch_detection(self):
        for old, new in (
                (b"mut data", b"mut fields"), (b"mut base", b"mut depth"),
                (b"mut base", b"mut data"), (b"mut base", b"mut pos"),
                (b"offset: usize", b"offset: u16"), (b"depth: u8", b"depth: usize"),
                (b"field::parse(data)", b"other::parse(data)"), (b"map_err", b"map"),
                (b"fields.push", b"fields.insert"), (b"payload: field.payload,", b"payload: data,"),
                (b"offset: base,", b"offset: depth,"), (b"depth > 0", b"depth >= 0"),
                (b"depth - 1", b"depth - 256"), (b"fields)?;", b"fields);"),
                (b"base += ", b"base -= "), (b"base + 2", b"base + 02"),
                (b"data = field.rest;", b"data = data;"),
                (b"Report { fields, end }", b"Report { fields, end: Ok(0) }"),
                (b"#[cfg(test)]", b"#[cfg(any())]"), (b"mod tests {", b"mod tests { {")):
            with self.subTest(old=old, new=new), self.assertRaises(r0.SourceError):
                extract(SOURCE.replace(old, new))
        for suffix in (b"pub fn more() {}", b"// extra", b"\xff", b"}"):
            with self.assertRaises(r0.SourceError) as caught:
                extract(SOURCE + suffix)
            self.assertEqual(caught.exception.offset, len(SOURCE))
        with self.assertRaises(r0.SourceError) as caught:
            extract(SOURCE + b" " * r0.MAX_SOURCE)
        self.assertEqual(caught.exception.kind, "INCONCLUSIVE")

    def test_dependent_controls_must_be_present_and_unique(self):
        for code in (b"", SOURCE * 2):
            with self.assertRaises(ValueError):
                adapter.prepare(code, SUBJECT)
        for controls in ((), (SOURCE, SOURCE), tuple(field_sequence.controls(SOURCE))[:1]):
            with patch.object(field_sequence, "controls", return_value=controls):
                with self.assertRaises(ValueError):
                    adapter.prepare(SOURCE, SUBJECT)

    def test_changed_decoder_and_measurements_are_refused(self):
        projection = adapter.prepare(SOURCE, SUBJECT)[3]
        rows = {"sequence.model": dict(subject=SUBJECT), "sequence.correspondence": projection}
        adapter.validate(rows)
        for key in projection:
            with self.assertRaises(ValueError):
                adapter.validate(rows | {"sequence.correspondence": projection | {key: None}})
        for key in rows:
            with self.assertRaises(ValueError):
                adapter.validate({k: v for k, v in rows.items() if k != key})
        for name in FILES:
            changed = FILES | {name: FILES[name] + b"\n"}
            with patch.object(field_sequence.a4, "read_crate", return_value=changed):
                with self.assertRaises(ValueError):
                    adapter.validate(rows)
