"""Reject disconnected meter, source, F5 and F6 evidence."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f6, isolate, meter, meter_target as target, native  # noqa: E402


def invoke(entry, x, y):
    return f6.interpret(f6.decode(f6.lower(f6.leaf(entry))), x, y)


class MeterTarget(unittest.TestCase):
    def test_equal_final_state_but_incorrect_fault_lane(self):
        for entry, x, y, lanes, expected in (("add", 255, 1, (0, 1, 37), 255),
                                             ("sub", 0, 1, (255, 2, 37), 0)):
            self.assertEqual(invoke(entry, x, y), lanes)
            self.assertEqual(target.adapt(entry, lanes), expected)
            data = bytes((1, x, 1 if entry == "add" else 2, y, 0, 0))
            correct = meter.simulate(data)
            self.assertEqual(target.trace(data, invoke), correct)

            def residue(op, left, right):
                low, _, saved = invoke(op, left, right)
                return low, 0, saved

            wrong = target.trace(data, residue)
            self.assertEqual(wrong[-2:], correct[-2:])
            self.assertEqual(wrong[3], lanes[0])
            self.assertNotEqual(wrong, correct)

    def test_complete_ordered_trace_and_fail_stop(self):
        data = bytes((3, 0, 0, 8, 1, 3, 1, 3, 3, 7, 255, 3, 2, 6, 3, 0))
        calls = [("add", 0, 3), ("add", 3, 3), ("sub", 6, 6)]
        for denied in (0, 1, 2, 3):
            visits = []

            def observed(entry, x, y):
                visits.append((entry, x, y))
                return None if len(visits) == denied + 1 else invoke(entry, x, y)

            actual = target.trace(data, observed)
            self.assertEqual(visits, calls[:denied + 1])
            self.assertEqual(actual, None if denied < 3 else meter.simulate(data))
        self.assertEqual(target.trace(b"", invoke), b"")
        for bad in (b"\x00", bytearray(), b"x" * (native.MAX_PACKET + 2)):
            with self.assertRaisesRegex(ValueError, "bad meter frames"):
                target.trace(bad, invoke)

    def test_reject_crossed_or_ill_typed_returns(self):
        for op, fault in (("add", 2), ("sub", 1)):
            self.assertIsNone(target.adapt(op, None))
            for bad in ((0, fault, 37), (0, 3, 37), (0, 0, 0), (0, 0), (-1, 0, 37),
                        (256, 0, 37), (False, 0, 37), (0, False, 37), [0, 0, 37]):
                with self.assertRaises(ValueError):
                    target.adapt(op, bad)
        with self.assertRaises(ValueError):
            target.adapt("wrap", (0, 0, 37))

    def test_incomplete_stream_and_omitted_domain(self):
        data = bytes((1, 0))
        expected = meter.simulate(data)
        raw = bytes((0, 0, 37)) * f6.PAIRS
        for broken in (None, raw[:-1], raw + bytes(3)):
            with self.assertRaisesRegex(ValueError, "incomplete meter"):
                target.compare(data, expected, broken)
        with self.assertRaisesRegex(ValueError, "missing meter pairs"):
            target.compare(data, expected, raw)
        with self.assertRaisesRegex(ValueError, "reply mismatch"):
            target.compare(data, expected, b"\x01" + raw[1:])
        with self.assertRaisesRegex(ValueError, "caller clobbered"):
            target.compare(data, expected, bytes(3) + raw[3:])

    def test_exact_conjunction_with_existing_campaigns(self):
        self.assertEqual(isolate.OUTPUTS["MeterTargetReplay.lean"], ("checked.json", "inventory.json"))
        _, data, expected, source, images, scope = target.measurement(native.ROOT)
        self.assertEqual(len(data), len(expected))
        self.assertEqual((scope["frames"], scope["pairs"], scope["faults"]), (394509, 131072, 65280))
        observed = {target.PHASE: scope, "e1.rust": source, **{name: images.copy() for name in f6.PHASES}}
        target.validate(observed)
        for phase, key in ((target.PHASE, "pairs"), ("e1.rust", "device"), ("e1.rust", "expected"),
                           ("f6.replay", "parents"), ("f6.compare", "images"), ("f6.controls", "checker")):
            changed = deepcopy(observed)
            changed[phase][key] = True
            with self.assertRaisesRegex(ValueError, "stale E2"):
                target.validate(changed)


if __name__ == "__main__":
    unittest.main()
