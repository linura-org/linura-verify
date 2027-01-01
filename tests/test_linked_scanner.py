"""Cross-component replay must bind the full matrix, not just the two baselines."""

from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence, linked_scanner as link, native, sequence_program, slice_source  # noqa: E402

FILES, _, SUBJECT = field_sequence.subject_inputs(native.ROOT)


class Link(unittest.TestCase):
    def test_exact_projection_product(self):
        packet, expected, _, _, details = link.prepare(FILES, SUBJECT)
        trials, matrix = json.loads(packet), json.loads(expected)
        self.assertEqual(set(trials), {"providers", "callers"})
        self.assertEqual(trials["providers"], [
            slice_source.Extractor(p, slice_source.FIELD).extract()
            for p, _ in slice_source.variants(FILES["field.rs"])
        ])
        self.assertEqual(trials["callers"], [
            sequence_program.Parser(c).extract() for c, _ in sequence_program.trials(FILES["sequence.rs"])
        ])
        self.assertEqual(matrix, [[p < 3 and c < 3 for c in range(15)] for p in range(12)])
        self.assertEqual(details["links"], 180)
        self.assertEqual(details["passed"], 9)
        self.assertLessEqual(len(packet), native.MAX_PACKET)

    def test_wrong_decoder_and_wrong_error_location_are_distinct(self):
        _, _, data, cases, _ = link.prepare(FILES, SUBJECT)
        self.assertEqual(data, bytes.fromhex("01 00000007 0300 0100 78 0000 01 00000005 0300 0000 01"))
        (p, c, good), (bad_p, same_c, wrong), (same_p, bad_c, reset) = cases
        self.assertEqual(p, same_p)
        self.assertEqual(c, same_c)
        self.assertNotEqual(p, bad_p)
        self.assertNotEqual(c, bad_c)
        self.assertEqual(good[-6:], bytes((0, 0, 4, 0, 0, 0)))
        self.assertEqual(reset, good[:-6] + bytes(6))
        self.assertEqual(wrong, bytes((2, 1, 0, 0, 0, 0)) * 2)

    def test_source_disagreement_and_incomplete_matrix(self):
        with self.assertRaisesRegex(ValueError, "different field provider"):
            link.prepare(FILES | {"field.rs": FILES["field.rs"] + b"\n"}, SUBJECT)
        codes, packet, answers, details = sequence_program.prepare(FILES["sequence.rs"], SUBJECT)
        with patch.object(sequence_program, "prepare", return_value=(codes, packet, answers, details)):
            with patch.object(slice_source, "prepare", return_value=((), b"[]", b"[]", {})):
                with self.assertRaisesRegex(ValueError, "incomplete link matrix"):
                    link.prepare(FILES, SUBJECT)

    def test_both_projections_and_link_are_required(self):
        details = link.prepare(FILES, SUBJECT)[-1]
        rows = {link.PHASE: details, "parser.correspondence": dict(projection=details["provider"]),
                "sequence.correspondence": dict(projection=details["caller"])}
        link.validate(rows)
        for name, row in rows.items():
            with self.assertRaises(ValueError):
                link.validate({key: value for key, value in rows.items() if key != name})
            for key in row:
                with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                    link.validate(rows | {name: row | {key: None}})
        stale = link.prepare(FILES, "0" * 64)[-1]
        with self.assertRaises(ValueError):
            link.validate(rows | {link.PHASE: stale, "sequence.correspondence": dict(projection=stale["caller"])})


if __name__ == "__main__":
    unittest.main()
