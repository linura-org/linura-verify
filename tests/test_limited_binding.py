"""Cross the A14 checked receiver's existing packet corpus with D6 budgets."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_binding, field_sequence, frame_limit, limited_binding as limited, native  # noqa: E402


class LimitedBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.crate = field_binding.crate_sources()
        cls.files, _, cls.subject = field_sequence.subject_inputs(native.ROOT)
        cls.data, cls.transcript, *_ = field_sequence.corpus()
        cls.packets, cls.peaks, cls.lean, cls.answers, cls.counts = limited.corpus(field_binding.probes)

    def test_only_the_reviewed_receiver_and_exact_controls_project(self):
        programs = limited.variants(self.crate["limited.rs"])
        self.assertEqual(list(programs), ["strict", "extra", "hidden", "header", "unbounded"])
        for name, code in programs.items():
            self.assertEqual(limited.project(code), name)
            with self.assertRaises(ValueError):
                limited.project(code + b"\n")
            if name != "strict":
                with self.assertRaises(ValueError):
                    limited.variants(code)
        good = programs["strict"]
        for before, after in ((b"observed, []", b"observed, _"),
                              (b"depth, slots", b"depth, 255"),
                              (b"checked_mul(8)", b"wrapping_mul(8)"),
                              (b"checked_add(6)", b"checked_add(7)"),
                              (b"raw.fields.len()", b"input.len() / 2"),
                              (b"offset.checked_add(2)", b"offset.checked_add(1)")):
            edited = good.replace(before, after)
            self.assertNotEqual(edited, good)
            with self.assertRaises(ValueError):
                limited.project(edited)
        with self.assertRaises(ValueError):
            limited.project(programs["extra"].replace(*limited.EDITS["header"]))

    def test_independent_depth_counts_current_bytes_and_packet_precedence(self):
        # Compute requirements from remaining depth, independently of
        # the Python campaign's sweep over absolute payload ends.
        lp = rp = 0
        actual = self.answers["strict"][:547591]
        for (d, source), maximum in zip(field_sequence.cases(), self.peaks, strict=True):
            fields, _ = field_sequence.logical(d, source)
            need = [(d - level + 1, level, offset) for level, offset, _ in fields if level]
            self.assertEqual(maximum, max([n for n, _, _ in need] or [0]))
            packet = field_sequence.observe(d, source)
            for raw, _ in field_binding.probes(packet):
                for slots in range(maximum):
                    n, level, header = next(row for row in need if row[0] > slots)
                    self.assertEqual(n, slots + 1)
                    point = bytes([2, level, n]) + header.to_bytes(4, "little")
                    self.assertEqual(self.lean[lp:lp+7], point)
                    self.assertEqual(actual[rp:rp+7], point)
                    lp += 7
                    rp += 7
                valid = int(raw == packet)
                self.assertEqual((self.lean[lp], actual[rp]), (valid, valid))
                lp += 1
                rp += 1
                if valid:
                    for _, start, size in fields:
                        expected = b"\x01" + field_sequence.frame(source[start+2:start+2+size])
                        self.assertEqual(actual[rp:rp+len(expected)], expected)
                        rp += len(expected)
        self.assertEqual((len(self.lean) - 11431, len(actual)), (lp, rp))
        self.assertEqual((lp, rp), (197406, 547591))
        self.assertEqual(self.counts["attempts"], 91446)
        self.assertEqual(self.counts["blocked_forgery"], 15415)

    def test_empty_views_can_move_without_changing_a_payload_byte(self):
        fields = [(1, 0, 0)]
        self.assertEqual(limited.borrow(bytes(2), fields, False), bytes([1, 0, 0]))
        self.assertEqual(limited.borrow(bytes(2), fields, True), bytes(3))
        with self.assertRaisesRegex(ValueError, "outside"):
            limited.borrow(bytes(2), [(1, 0, 1)], False)
        previous = {name: row[:-91591] for name, row in self.answers.items()}
        self.assertEqual({name: len(row) for name, row in previous.items()},
                         dict(strict=547591, extra=739548, hidden=441631, header=547591, unbounded=547591))
        self.assertEqual(len(set(previous.values())), 4)
        self.assertEqual(previous["unbounded"], previous["strict"])
        self.assertEqual(len(set(self.answers.values())), 5)

    def test_exact_width_prevents_decoder_work_even_when_every_verdict_matches(self):
        strict = self.answers["strict"][-91591:-145]
        bypass = self.answers["unbounded"][-91591:-145]
        expected = bytearray()
        for (d, source), maximum in zip(field_sequence.cases(), self.peaks, strict=True):
            fields, _ = field_sequence.logical(d, source)
            self.assertLessEqual(2 * len(fields), len(source))
            for _, clause in field_binding.probes(field_sequence.observe(d, source)):
                expected.extend(bytes(maximum))
                expected.append(clause != "count")
        self.assertEqual(strict, expected)
        bits = self.lean[-11431:]
        unpacked = bytes((n >> i) & 1 for n in bits for i in range(8))
        self.assertEqual(unpacked, expected + bytes(2))
        self.assertEqual((len(strict), sum(strict), sum(bypass)), (91446, 71414, 73786))
        self.assertTrue(all(x <= y for x, y in zip(strict, bypass, strict=True)))
        self.assertEqual(self.counts["avoided"], 2372)

    def test_large_records_reach_only_the_unbounded_decoder(self):
        def reads(key):
            data = self.answers[key][-145:]
            return [(data[k], int.from_bytes(data[k+1:k+5], "little")) for k in range(0, 145, 5)]

        guarded = [(0, 0)] * 22 + [(1, 2), (0, 0), (1, 0), (1, 0)] + [(0, 0)] * 3
        self.assertEqual(reads("strict"), guarded)
        self.assertEqual(reads("unbounded"), [(1, 0)] * 22 + [(1, 2), (1, 2), (1, 0), (1, 0),
                                                               (1, 120000), (1, 0), (0, 0)])
        self.assertEqual(len(limited.additional(False)), 29 * 5)

    def test_overspend_and_masking_are_distinct_from_a_packet_mismatch(self):
        blocks = [(2, 1, 0), (1, 2, 4)]
        self.assertEqual(limited.verdict(blocks, 1, False, "strict"), bytes([2, 1, 2, 4, 0, 0, 0]))
        self.assertEqual(limited.verdict(blocks, 1, True, "extra"), bytes([1]))
        self.assertEqual(limited.verdict(blocks, 1, True, "hidden"), bytes([0]))
        self.assertEqual(limited.verdict(blocks, 2, False, "strict"), bytes([0]))

    def test_missing_trials_or_oversize_records_do_not_count(self):
        with patch.object(native, "MAX_PACKET", len(self.packets)-1), self.assertRaisesRegex(ValueError, "controls"):
            limited.corpus(field_binding.probes)
        with self.assertRaisesRegex(ValueError, "coverage"):
            limited.corpus(lambda packet: [(packet, "valid")])

    def test_budget_evidence_binds_exact_components(self):
        packet = dict(subject=self.subject, projection=self.subject)
        scope, units, sources, *_ = field_binding.prepare(self.files, packet, self.data, self.transcript)
        self.assertEqual(len(units["expected"]), 986000 + 11431)
        self.assertEqual(sources["bindings.bin"], self.packets)
        details = scope["limited"]
        rows = {limited.PHASE: dict(details, binding=scope["projection"]),
                field_binding.PHASE: scope, frame_limit.PHASE: dict(frames=details["frames"]),
                "frames.stack": dict(subject=details["frames"])}
        limited.validate(rows)
        for key in rows:
            with self.assertRaises(ValueError):
                limited.validate({k: v for k, v in rows.items() if k != key})
        for row, key in ((limited.PHASE, "decodes"), (limited.PHASE, "avoided"),
                         (limited.PHASE, "stress"), (limited.PHASE, "blocked"), (limited.PHASE, "projection"),
                         (field_binding.PHASE, "projection"), (frame_limit.PHASE, "frames"),
                         ("frames.stack", "subject")):
            with self.assertRaises(ValueError):
                limited.validate(rows | {row: rows[row] | {key: None}})
        with self.assertRaisesRegex(ValueError, "detached bounded decoder"):
            limited.prepare(self.crate, sources | {"field.rs": b""}, field_binding.probes)


if __name__ == "__main__":
    unittest.main()
