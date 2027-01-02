"""D6 first blocked descent and pressure evidence controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence, frame_limit, native, sequence_frames  # noqa: E402

frame = field_sequence.frame


def points(depth, data):
    return sequence_frames.traversal(depth, field_sequence.observe(depth, data))[3]


class FirstBlocked(unittest.TestCase):
    def test_siblings_release_slots_before_a_deeper_descent(self):
        data = frame(b"") + frame(frame(frame(b"")))
        self.assertEqual(points(3, data), [(3, 1, 0), (2, 2, 4), (1, 3, 6)])
        self.assertEqual(points(1, data), [(1, 1, 0)])
        self.assertEqual(points(0, data), [])

    def test_first_fault_preempts_an_unreachable_location(self):
        self.assertEqual(points(3, b""), [])
        for fault in (b"x", b"\xfe\xff", b"\x01\x00"):
            later = frame(frame(frame(b"")))
            self.assertEqual(points(3, frame(fault) + later), [(3, 1, 0)])
            self.assertEqual(points(3, fault), [])

    def test_offset_above_a_single_u16_and_full_byte_depth(self):
        data = frame(b"") * 32768 + frame(frame(b""))
        self.assertEqual(points(2, data), [(2, 1, 0), (1, 2, 65538)])
        nested = b""
        for _ in range(255):
            nested = frame(nested)
        self.assertEqual(points(255, nested), [(255-i, i+1, 2*i) for i in range(255)])

    def test_edited_guard_is_not_a_valid_extraction(self):
        raw = (native.ROOT / "profiles/frames/bounded.rs").read_bytes()
        self.assertEqual(frame_limit.project(raw), [True] * 4)
        edited = raw
        for i, (good, bad) in enumerate(frame_limit.EDITS):
            candidate = raw.replace(good, bad)
            self.assertEqual(frame_limit.project(candidate), [j != i for j in range(4)])
            edited = edited.replace(good, bad)
        for changed in (edited, raw + b" ", raw.replace(b"live += 1", b"live += 0"), b""):
            with self.assertRaisesRegex(ValueError, "unsupported descent"):
                frame_limit.project(changed)

    def test_exact_capacity_closes_the_sequence_of_denials(self):
        record = [(2, 1, 0), (1, 2, 4)]
        strict = frame_limit.encode(record, (True,) * 4)
        self.assertEqual(strict, bytes([1, 2, 1, 0, 0, 0, 0, 1, 1, 2, 4, 0, 0, 0, 0]))
        self.assertEqual(frame_limit.encode(record, (False, True, True, True)), strict[7:] + b"\0")
        self.assertEqual(frame_limit.encode([], (False, True, True, True)), b"\0")
        for i in range(4):
            self.assertNotEqual(frame_limit.encode(record, [j != i for j in range(4)]), strict)

    def test_campaign_links_real_frames_and_all_refusals(self):
        inputs = sequence_frames.sources(native.ROOT)
        data = sequence_frames.corpus()[0]
        _, _, answers, oracle, details = frame_limit.prepare(inputs, data)
        self.assertEqual(len(set(answers)), 5)
        self.assertEqual(len(oracle), 194946)
        self.assertEqual(details["refusals"], 3590)
        self.assertEqual(details["nonzero_offsets"], 1636)
        row = {frame_limit.PHASE: details, "frames.stack": {"subject": details["frames"]}}
        frame_limit.validate(row)
        for key in details:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "detached descent"):
                frame_limit.validate(row | {frame_limit.PHASE: details | {key: None}})
        with self.assertRaisesRegex(ValueError, "detached descent"):
            frame_limit.validate(row | {"frames.stack": {"subject": "0"*64}})


if __name__ == "__main__":
    unittest.main()
