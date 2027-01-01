"""Compose three consumer projections without reading spare or refused bytes."""

from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffered_scanner as pipe, field_sequence, linked_scanner, native, r0  # noqa: E402


class BufferedScanner(unittest.TestCase):
    def test_consumes_only_checked_view(self):
        client = (native.ROOT / "profiles/buffered/input.rs").read_bytes()
        self.assertTrue(pipe.project(client))
        self.assertFalse(pipe.project(client.replace(b"_buffer.as_slice()", b"_batch")))
        for value in (b"&_batch[..]", b"_buffer.bytes", b"_buffer.as_slice(); _batch", b"unbound"):
            with self.assertRaises(r0.SourceError):
                pipe.project(client.replace(b"_buffer.as_slice()", value))
        with self.assertRaises(r0.SourceError):
            pipe.project(client + b"fn select() {}")

    def test_spare_and_refused_bytes_cannot_complete_a_field(self):
        data = bytes((2, 0, 42))
        published = pipe.observe(4, 0, data, "published")
        self.assertEqual(published[-6:], bytes((2, 0, 0, 0, 0, 0)))
        self.assertEqual(pipe.observe(4, 0, data, "spare")[-6:], bytes((4, 0, 4, 0, 0, 0)))
        refused = bytes((1, 0, 42))
        self.assertEqual(pipe.observe(2, 0, refused, "published")[-6:], bytes((2, 0, 0, 0, 0, 0)))
        self.assertEqual(pipe.observe(2, 0, refused, "attempted")[-6:], bytes((4, 0, 3, 0, 0, 0)))

    def test_full_state_is_invariant_under_rejected_suffixes(self):
        full = field_sequence.frame(field_sequence.frame(b""))
        answer = pipe.observe(4, 1, full, "published")
        self.assertEqual(answer[-6:], bytes((4, 0, 4, 0, 0, 0)))
        for suffix in (b"\x01", b"\x00\x00", b"\xfe\xff", bytes(range(256))):
            later = pipe.observe(4, 1, full + suffix, "published")
            self.assertEqual(later[4:], answer[4:])
            self.assertEqual(int.from_bytes(later[:4], "little"), len(suffix))
        self.assertNotEqual(pipe.observe(4, 1, full + b"\x01", "overwrite")[4:], answer[4:])
        self.assertEqual(pipe.observe(0, 2, full, "published")[-6:], bytes((4, 0, 0, 0, 0, 0)))

    def test_rejection_changes_needed_slots_only_if_the_wrong_input_is_selected(self):
        frame = field_sequence.frame
        full = frame(frame(b""))
        data = full + frame(full)
        for extra in (b"", b"\x00", b"\xff\xff"):
            published = pipe.observe(4, 3, data + extra, "published")
            self.assertEqual(pipe.pressure(3, published, 4), 2)
        attempted = pipe.observe(4, 3, data, "attempted")
        self.assertEqual(pipe.pressure(3, attempted, len(data)), 3)
        with self.assertRaisesRegex(ValueError, "impossible"):
            pipe.pressure(3, attempted, 4)

    def test_first_failure_preempts_high_pressure_sibling(self):
        frame = field_sequence.frame
        data = frame(b"x") + frame(frame(frame(b"")))
        report = pipe.observe(32, 3, data, "published")
        self.assertEqual(report[-6:], bytes((0, 2, 2, 0, 0, 0)))
        self.assertEqual(pipe.pressure(3, report, len(data)), 1)
        self.assertEqual(pipe.pressure(0, pipe.observe(32, 0, data, "published"), len(data)), 0)

    def test_budget_needs_complete_record_and_real_ancestry(self):
        report = pipe.observe(2, 1, bytes(2), "published")
        self.assertEqual(pipe.pressure(1, report, 2), 1)
        for invalid in (report[:4], report[:-1], report[:8] + bytes(1) + report[9:]):
            with self.assertRaises(ValueError):
                pipe.pressure(1, invalid, 2)

    def test_complete_product_and_controls(self):
        files, _, subject = field_sequence.subject_inputs(native.ROOT)
        packet, decisions, _, _, links = linked_scanner.prepare(files, subject)
        request, expected, data, outputs, builds, _, details = pipe.prepare(files, packet, decisions, links)
        self.assertEqual(json.loads(request)["parsers"], json.loads(packet))
        self.assertEqual(len(json.loads(request)["buffers"]), 15)
        self.assertEqual(json.loads(expected), [
            [[[(i < 3 and j < 3 and k < 3 and use) for k in range(15)] for j in range(12)]
             for i in range(15)] for use in (True, False)
        ])
        self.assertEqual(set(builds), set(outputs))
        self.assertEqual(len(set(outputs.values())), 4)
        self.assertEqual(details["budget"], dict(one_short=989, fault_with_frames=893,
                                                 full_with_frames=362, attempted=1004,
                                                 spare=23, overwrite=120))
        self.assertEqual(details["trials"], 16243)
        self.assertEqual(details["rejecting_batches"], 10367)
        self.assertEqual(details["changed"], dict(attempted=6051, spare=5432, overwrite=6174))
        self.assertLessEqual(max(map(len, (data, *outputs.values()))), native.MAX_PACKET)

    def test_stale_component_or_partial_matrix_cannot_pass(self):
        current = pipe.current()
        rows = {"frames.stack": dict(subject=current["frames"]), pipe.PHASE: current,
                linked_scanner.PHASE: dict(subject=current["links"]),
                "buffer.correspondence": dict(projection=current["buffer"])}
        pipe.validate(rows)
        for key in rows:
            with self.subTest(key=key), self.assertRaises(ValueError):
                pipe.validate(rows | {key: {}})
        with self.assertRaises(ValueError):
            pipe.validate(rows | {pipe.PHASE: current | {"programs": 5399}})


if __name__ == "__main__":
    unittest.main()
