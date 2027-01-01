"""E1 traces are interpreted in order and never authorize release."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import meter, meter_monitor as monitor, meter_stream as stream, native, replay  # noqa: E402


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


# All three jobs receive the same coordinator root. Compiler directories
# are distinct even though the arithmetic helpers and device ID agree.
PROFILES = (meter.RUST, (meter.DEVICE, *stream.RUST), (meter.DEVICE, *monitor.RUST))


class MeterIsolationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve()
        self.root = self.out / "source"
        native.copy_inputs(self.root, meter.FUNCTIONS)
        self.files = {name: (native.ROOT / name).read_bytes() for files in PROFILES
                      for name in (*files, *meter.FUNCTIONS)}

    def test_worker_does_not_create_shared_profile_files(self):
        def contents():
            return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = contents()
        for files in PROFILES:
            inputs = meter.rust_inputs(self.root, files)
            self.assertEqual(inputs, {p: self.files[p] for p in (*files, *meter.FUNCTIONS)})
            self.assertEqual(contents(), before)
            self.assertFalse((self.root / "profiles").exists())

    def test_sibling_paused_in_truncate_window(self):
        # Hold the old shared destination open between truncate and write.
        # Neither an empty nor a partial file may be read, replaced or filled.
        target = self.root / meter.DEVICE
        target.parent.mkdir(parents=True)
        for partial in (b"", self.files[meter.DEVICE][:17]):
            with target.open("wb") as writer:
                writer.write(partial)
                writer.flush()
                with ThreadPoolExecutor(max_workers=3) as pool:
                    results = list(pool.map(lambda files: meter.rust_inputs(self.root, files), PROFILES))
                self.assertEqual(target.read_bytes(), partial)
                for inputs, files in zip(results, PROFILES, strict=True):
                    expected = {p: self.files[p] for p in (*files, *meter.FUNCTIONS)}
                    self.assertEqual(inputs, expected)
                    self.assertEqual(replay.identity(inputs), replay.identity(expected))
                self.assertEqual(len({meter.device_id(inputs) for inputs in results}), 1)
        self.assertEqual(set(target.parent.iterdir()), {target})

    def test_real_input_damage_is_not_repaired_from_another_worker(self):
        checkout = self.out / "checkout"
        native.copy_inputs(checkout, self.files)
        unit = checkout / meter.DEVICE
        helper = self.root / meter.FUNCTIONS[0]
        with patch.object(native, "ROOT", checkout):
            for bad in (b"", b"x" * (native.MAX_PACKET + 1)):
                unit.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, "meter source size"):
                    meter.rust_inputs(self.root, meter.RUST)
            unit.unlink()
            with self.assertRaisesRegex(ValueError, "regular meter source"):
                meter.rust_inputs(self.root, meter.RUST)
            unit.symlink_to(self.root / meter.FUNCTIONS[1])
            with self.assertRaisesRegex(ValueError, "regular meter source"):
                meter.rust_inputs(self.root, meter.RUST)
            unit.unlink()
            unit.write_bytes(self.files[meter.DEVICE])
            helper.write_bytes(b"stale")
            with self.assertRaisesRegex(ValueError, "staged meter helper changed"):
                meter.rust_inputs(self.root, meter.RUST)
            self.assertEqual(helper.read_bytes(), b"stale")

    def test_staged_or_checkout_drift_during_control_fails(self):
        checkout = self.out / "checkout"
        native.copy_inputs(checkout, self.files)
        with patch.object(native, "ROOT", checkout):
            for i, changed in enumerate((self.root / meter.FUNCTIONS[0], checkout / meter.DEVICE,
                                         checkout / stream.RUST[1])):
                answers = iter([b"clean", b"fault"])

                def compiler(run, work, lines, limit):
                    (work / "__driver.rs").write_bytes("\n".join(lines).encode("ascii"))
                    answer = next(answers)
                    if answer == b"fault":
                        changed.write_bytes(changed.read_bytes() + b"\n")
                    return answer, answer

                original = changed.read_bytes()
                inputs = meter.rust_inputs(self.root, PROFILES[1])
                with patch.object(meter.a1, "rust_outputs", side_effect=compiler), self.assertRaisesRegex(
                        ValueError, "meter (checkout|helper) changed"):
                    meter.compare_rust(self.root, self.out / str(i), None, inputs, *stream.RUST, "chunks.bin",
                                       b"data", b"clean", b"fault", b"\n        self.pending\n",
                                       b"\n        self.pending = None;\n        self.pending\n")
                changed.write_bytes(original)

    def test_shared_basename_cannot_overwrite_a_dependency(self):
        for other in (meter.DEVICE, "profiles/other/device.rs", "profiles/meter/credit.rs"):
            with self.assertRaisesRegex(ValueError, "overlapping"):
                meter.rust_inputs(self.root, (*meter.RUST, other))
        with self.assertRaisesRegex(ValueError, "missing"):
            meter.rust_inputs(self.root, stream.RUST)
