"""E1 traces are interpreted in order and never authorize release."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import meter, native  # noqa: E402


class MeterTests(unittest.TestCase):
    def test_initialization_and_empty_prefix(self):
        self.assertEqual(meter.simulate(b""), b"")
        self.assertEqual(meter.simulate(bytes([3, 0])), bytes([1, 0]))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            meter.simulate(b"\1")

    def test_repeat_is_a_second_transition(self):
        frames = bytes([1, 150, 1, 150, 2, 128, 2, 128, 3, 0])
        self.assertEqual(meter.simulate(frames), bytes([1, 150, 1, 255, 1, 127, 1, 0, 1, 0]))

    def test_bad_frame_preserves_state_and_returns_an_error(self):
        for frame in ((0, 1), (3, 255), (4, 0), (255, 255)):
            trace = bytes([1, 9, *frame, 3, 0])
            self.assertEqual(meter.simulate(trace), bytes([1, 9, 0, 9, 1, 9]))
            self.assertEqual(meter.simulate(trace, reset=False), meter.simulate(trace))

    def test_first_disagreement_and_repeated_reset(self):
        trace = bytes([1, 1, 0, 0, 0, 0, 3, 0])
        self.assertEqual(meter.simulate(trace), bytes([1, 1, 1, 0, 1, 0, 1, 0]))
        self.assertEqual(meter.simulate(trace, reset=False), bytes([1, 1] * 4))

    def test_exercise_covers_every_arithmetic_transition(self):
        stream = list(meter.frames())
        self.assertEqual(len(stream), 394509)
        self.assertEqual(set(tag for tag, _ in stream), set(range(256)))
        suffix = stream[-256 * (5 + 256 * 6):]
        for s in range(256):
            start = s * (5 + 256 * 6) + 5
            chunk = suffix[start:start + 256 * 6]
            self.assertEqual(chunk, [item for x in range(256) for tag in (1, 2)
                                     for item in ((0, 0), (1, s), (tag, x))])

    def test_replay_needs_both_polarities_for_the_exact_device(self):
        device, negative = [dict(root=root, axioms=["propext"]) for root in ("Replay.device", "Replay.noReset")]
        stream = [dict(root=root, axioms=["propext"])
                  for root in ("Replay.stream", "Replay.lostTag", "Replay.splitFrame")]
        meter.audit([device, negative, *stream])
        for bad in ([], [device], [negative, device], [device, device], [device, negative, device],
                    [device, dict(negative, axioms=["Classical.choice"])], [dict(device, safe=True), negative]):
            with self.assertRaises(ValueError):
                meter.audit(bad + stream)
        for bad in ([], stream[:2], stream[1:], stream[::-1], stream + stream,
                    [stream[0], stream[1], stream[1]], [dict(stream[0], axioms=["Quot.sound"]), *stream[1:]]):
            with self.assertRaises(ValueError):
                meter.audit([device, negative, *bad])

    def test_public_replay_is_independent_of_device_code(self):
        self.assertFalse(any("meter" in path.lower() for path in native.CONSUMER_INPUTS))
