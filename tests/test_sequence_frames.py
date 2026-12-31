"""Parent continuation lifetime is distinct from declared depth or total work."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence, sequence_frames as frames  # noqa: E402

frame = field_sequence.frame


def trace(depth, data):
    return frames.pressure(depth, field_sequence.observe(depth, data))


class SequenceFrames(unittest.TestCase):
    def test_sibling_release_and_empty_child(self):
        empty = frame(b"")
        self.assertEqual(trace(255, b""), (0, 0, 0))
        self.assertEqual(trace(0, empty * 4), (0, 0, 0))
        self.assertEqual(trace(255, empty * 4), (1, 0, 4))
        nested = frame(frame(empty * 4))
        self.assertEqual(trace(3, nested * 2), (3, 2, 12))
        self.assertEqual(trace(2, nested * 2), (2, 2, 4))
        self.assertEqual(trace(1, nested * 2), (1, 1, 2))

    def test_first_fault_suppresses_deeper_sibling(self):
        deeper = frame(frame(frame(b"")))
        for child, tag in ((b"x", 0), (b"\xfe\xff", 1), (b"\x01\x00", 2)):
            data = frame(child) + deeper
            report = field_sequence.observe(3, data)
            self.assertEqual(frames.pressure(3, report), (1, 1, 1))
            self.assertEqual(report[-6:], bytes((tag, 2, 2, 0, 0, 0)))
            self.assertEqual(trace(3, deeper + frame(child)), (3, 2, 4))
        self.assertEqual(trace(255, b"\xfe\xff"), (0, 0, 0))

    def test_tight_depth_and_byte_bounds(self):
        data = b""
        for depth in range(1, 256):
            data = frame(data)
            peak, _, total = trace(depth, data)
            self.assertEqual((peak, total), (depth, depth))
            self.assertEqual(2*peak, len(data))
            self.assertEqual(trace(depth-1, data)[0], depth-1)
        self.assertEqual(trace(255, data*2), (255, 254, 510))

    def test_offsets_beyond_one_field(self):
        full = frame(frame(b"x" * 65531))
        data = full + frame(b"\xfe\xff")
        report = field_sequence.observe(1, data)
        self.assertEqual(frames.pressure(1, report), (1, 1, 2))
        self.assertEqual(report[-6:-4], bytes((1, 0)))
        self.assertEqual(int.from_bytes(report[-4:], "little"), 65537)

    def test_malformed_header_trace(self):
        report = field_sequence.observe(1, frame(b""))
        for bad in (b"", report[:-1], bytes([4])+report[1:], report[:1]+bytes([0])+report[2:]):
            with self.assertRaises(ValueError):
                frames.pressure(1, bad)

    def test_corpus_and_cross_phase_scope(self):
        data, expected, counts = frames.corpus()
        self.assertEqual(len(set(frames.cases())), 16199)
        self.assertEqual((len(data), len(expected)), (434361, 171525))
        self.assertEqual(counts, dict(cases=16203, positive=1954, maximum=4, error=15874,
                                      empty_skipped=475, cumulative=305, declared=11277))
        row = frames.measurement(frames.sources(frames.native.ROOT), data, expected, counts)
        good = dict.fromkeys(frames.PHASES, row)
        frames.validate(good)
        for key in frames.PHASES:
            with self.assertRaises(ValueError):
                frames.validate({p: row for p in frames.PHASES if p != key})
        for key in ("subject", "batch", "counts"):
            changed = deepcopy(row)
            changed[key] = "b"*64
            with self.assertRaises(ValueError):
                frames.validate(dict.fromkeys(frames.PHASES, changed))
            with self.assertRaises(ValueError):
                frames.validate(good | {frames.PHASES[-1]: changed})
