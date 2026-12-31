"""Audit per-window allocation accounting, controls and diagnostic isolation."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffer_allocation as meter, fixed_buffer, native  # noqa: E402


class BufferAllocation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.baseline, cls.control = meter.corpus()

    def test_functional_transcript_and_allocation_windows(self):
        # Parse independently of the event encoder. Failure, reads, iteration
        # and release must not be able to hide one another's allocations.
        self.assertEqual(self.data, fixed_buffer.corpus()[0])
        probe = bytes([1, 1, 1, 2, 23 + 19 + 32, 23 + 19 + 32])
        self.assertEqual(self.baseline[:6], probe)
        self.assertEqual(self.control[:6], probe)
        offset = 6
        states = set()
        for capacity, data in fixed_buffer.cases():
            state = "empty" if not data else "partial" if len(data) < capacity else "full"
            record = fixed_buffer.observe(capacity, data)
            for unwind in (0, 1):
                states.add((state, unwind))
                end = offset + len(record)
                self.assertEqual(self.baseline[offset:end], record)
                self.assertEqual(self.control[offset:end], record)
                offset = end
                windows = [bytes(6)]  # construction
                for n in range(len(data) + 1):
                    if n:
                        windows.append(bytes(6) if n <= capacity else bytes([1, 0, 0, 1, 13, 13]))
                    windows.extend((bytes([1, 0, 0, 1, 7, 7]), bytes([5, 0, 0, 5, 35, 35])))
                end = offset + 6 * len(windows)
                self.assertEqual(self.baseline[offset:end], bytes(end - offset))
                self.assertEqual(self.control[offset:end], b"".join(windows))
                self.assertEqual(self.baseline[end:end+7], bytes([unwind]) + bytes(6))
                self.assertEqual(self.control[end:end+7], bytes([unwind, 1, 0, 0, 1, 17, 17]))
                offset = end + 7
        self.assertEqual(states, {(s, u) for s in ("empty", "partial", "full") for u in (0, 1)})
        self.assertEqual(offset, len(self.baseline))
        self.assertEqual(offset, len(self.control))

    def test_exact_fault_and_corpus_coverage(self):
        source = fixed_buffer.sources(native.ROOT / "profiles/buffer")["fixed.rs"]
        self.assertNotEqual(source, meter.control(source))
        for bad in (b"", source * 2, source.replace(b"&self.bytes[..self.len]", b"&[]")):
            with self.assertRaises(ValueError):
                meter.control(bad)
        with patch.object(fixed_buffer, "cases", return_value=[(1, b"*c")]), self.assertRaises(ValueError):
            meter.corpus()

    def test_neither_build_can_use_the_other_transcript(self):
        for level in (0, 3):
            meter.compare(self.baseline, self.baseline, "baseline", level)
            for actual in (self.control, self.baseline[:-1], self.baseline + b"\0",
                           bytes(6) + self.baseline[6:], self.baseline[:-1] + b"\1"):
                with self.assertRaisesRegex(ValueError, f"opt={level}"):
                    meter.compare(actual, self.baseline, "baseline", level)
            with self.assertRaises(ValueError):
                meter.compare(self.baseline, self.control, "control", level)

    def test_exact_harness_inventory(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in meter.RUST:
                (root / name).write_bytes(b"// harness")
            self.assertEqual(set(meter.sources(root)), set(meter.RUST))
            (root / "extra.rs").write_bytes(b"")
            with self.assertRaises(ValueError):
                meter.sources(root)
            (root / "extra.rs").unlink()
            (root / "meter.rs").unlink()
            with self.assertRaises(ValueError):
                meter.sources(root)
            (root / "meter.rs").symlink_to(root / "trial.rs")
            with self.assertRaises(ValueError):
                meter.sources(root)

    def test_same_subject_and_counts_for_both_phases(self):
        scope = dict(subject="a" * 64, corpus="b" * 64, expected="c" * 64, control="d" * 64,
                     **meter.COUNTS)
        observed = {name: scope for name in meter.PHASES}
        meter.validate(observed)
        for name in observed:
            with self.assertRaises(ValueError):
                meter.validate({name: scope})
            for key in scope:
                with self.assertRaises(ValueError):
                    meter.validate(observed | {name: scope | {key: "e" * 64}})
        for change in (dict(rejected=0), dict(unwinds=True), dict(control=scope["expected"])):
            with self.assertRaises(ValueError):
                meter.validate({name: scope | change for name in observed})
        self.assertTrue({"tools/buffer_allocation.py", *("profiles/allocation/" + name for name in meter.RUST)}
                        .isdisjoint(native.CONSUMER_INPUTS))
