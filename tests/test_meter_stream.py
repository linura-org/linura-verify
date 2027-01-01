"""E1 stream framing, differential controls and isolation of the diagnostic."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import meter, meter_stream as stream, native  # noqa: E402


def unpack(transcript):
    """Separate emitted replies, intermediate pending markers and final status."""
    replies, markers = bytearray(), []
    for i in range(0, len(transcript) - 2, 2):
        tag, value = transcript[i:i + 2]
        if tag <= 1:
            replies.extend((tag, value))
        else:
            markers.append((len(replies) // 2, tag, value))
    return bytes(replies), markers, tuple(transcript[-2:])


class StreamTests(unittest.TestCase):
    def test_partial_and_empty_are_distinct(self):
        self.assertEqual(stream.observations(()), bytes([4, 0]))
        self.assertEqual(stream.observations((b"",)), bytes([2, 0, 4, 0]))
        for tag in range(256):
            partial = (bytes([tag]), b"")
            self.assertEqual(stream.observations(partial), bytes([3, tag, 3, tag, 5, tag]))
            self.assertEqual(stream.observations(partial, discard=True), bytes([2, 0, 2, 0, 4, 0]))
            finished = stream.observations((*partial, b"\0"))
            self.assertEqual(finished, bytes([3, tag, 3, tag]) + meter.simulate(bytes([tag, 0])) + bytes([2, 0, 4, 0]))

    def test_reset_waits_for_data_and_invalid_frames_preserve_state(self):
        chunks = (bytes([1, 21, 0]), b"", bytes([7, 3, 0, 0]), bytes([0, 3]), bytes([0, 255]), b"\0")
        replies, boundaries, end = unpack(stream.observations(iter(chunks)))
        self.assertEqual(replies, bytes([1, 21, 0, 21, 1, 21, 1, 0, 1, 0, 0, 0]))
        self.assertEqual(boundaries, [(1, 3, 0), (1, 3, 0), (3, 3, 0), (4, 3, 3), (5, 3, 255), (6, 2, 0)])
        self.assertEqual(end, (4, 0))
        self.assertEqual(stream.observations((b"\1", b"", b"\7"), discard=True), bytes([2, 0] * 3 + [4, 0]))

    def test_all_partitions_return_the_same_trace_and_tail(self):
        partitions = {chunks for chunks in stream.cases() if b"".join(chunks) == stream.SAMPLE}
        self.assertEqual(len(partitions), 2 ** (len(stream.SAMPLE) - 1))
        for chunks in partitions:
            replies, markers, end = unpack(stream.observations(chunks))
            self.assertEqual(replies, bytes([1, 150, 1, 255, 0, 255, 1, 0, 1, 0]))
            self.assertEqual(end, (5, 0))
            self.assertNotEqual(stream.observations(chunks), stream.observations(chunks, discard=True))
            seen = 0
            for chunk, marker in zip(chunks, markers, strict=True):
                seen += len(chunk)
                self.assertEqual(marker, (seen // 2, 3, chunk[-1]) if seen % 2 else (seen // 2, 2, 0))

    def test_corpus_and_transport_boundaries(self):
        cases = list(stream.cases())
        self.assertEqual((len(set(cases)), len(cases), sum(map(len, cases))), (1801, 1801, 12850))
        self.assertEqual(stream.encode((b"", b"\x00\xff")), bytes([2, 0, 0, 0, 2, 0, 0, 255]))
        self.assertNotEqual(stream.encode((b"ab",)), stream.encode((b"a", b"b")))
        for chunks in ((b"x" * 65536,), (b"",) * 65536):
            with self.assertRaises(ValueError):
                stream.encode(chunks)
        for chunks in cases:
            replies, markers, end = unpack(stream.observations(chunks))
            data = b"".join(chunks)
            self.assertEqual(len(markers), len(chunks))
            self.assertEqual(replies, meter.simulate(data[:len(data) // 2 * 2]))
            self.assertEqual(end, (5, data[-1]) if len(data) % 2 else (4, 0))

    def test_changed_rust_results_and_inputs_fail(self):
        def trial(outputs, *, drift=None):
            def simulate(run, work, lines, limit):
                (work / "__driver.rs").write_bytes("\n".join(lines).encode("ascii"))
                if drift:
                    (work / drift).write_bytes(b"substitution")
                return next(outputs)

            with TemporaryDirectory() as tmp, patch.object(meter.a1, "rust_outputs", side_effect=simulate):
                native.copy_inputs(Path(tmp) / "source", meter.FUNCTIONS)
                stream.exercise(Path(tmp) / "source", Path(tmp) / "build", None)

        expected = b"".join(stream.observations(c) for c in stream.cases())
        broken = b"".join(stream.observations(c, discard=True) for c in stream.cases())
        self.assertNotEqual(expected, broken)
        for results in ([(expected, expected[:-2])], [(broken, broken)],
                        [(expected, expected), (expected, expected)], [(expected, expected), (broken[:-2], broken)]):
            with self.assertRaisesRegex(ValueError, "meter observation mismatch"):
                trial(iter(results))
        for name in ("device.rs", "stream.rs", "chunks.bin", "__driver.rs", "credit.rs", "remaining.rs"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "meter input changed"):
                trial(iter([(expected, expected)]), drift=name)

    def test_measurement_scope(self):
        packet, device = "1" * 64, "2" * 64
        proof = dict(packet=packet, controls=3, roots=list(meter.ROOTS))
        details = dict(device=device, program="3" * 64, input="4" * 64, expected="5" * 64,
                       discarded="6" * 64, cases=1801, chunks=12850)
        data = {"m0.cold": dict(packet=packet), "e1.traces": proof, "e1.rust": dict(device=device),
                "e1.stream": details}
        stream.validate(data)
        for key in data:
            with self.assertRaises(ValueError):
                stream.validate({k: v for k, v in data.items() if k != key})
        for row in (dict(proof, roots=proof["roots"][:2]), dict(proof, controls=2), dict(proof, packet=device)):
            with self.assertRaises(ValueError):
                stream.validate(data | {"e1.traces": row})
        for change in (dict(device=packet), dict(input=""), dict(discarded=details["expected"]),
                       dict(chunks=12849), dict(cases=1800)):
            with self.assertRaises(ValueError):
                stream.validate(data | {"e1.stream": details | change})
        self.assertTrue({"lean/MeterStream.lean", "tools/meter_stream.py", *stream.RUST}
                        .isdisjoint(native.CONSUMER_INPUTS))


if __name__ == "__main__":
    unittest.main()
