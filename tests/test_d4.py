"""Check the arena proposal, exact packet binding and resource measurement scope."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import d1, d2, d4, f3, native  # noqa: E402
from tools.evidence import canonical, reference  # noqa: E402


class Arena(unittest.TestCase):
    def test_alignment_and_disjoint_intervals_for_every_small_partition(self):
        for operands in range(1, 14):
            for frames in range(1, 14):
                pair = [operands, frames]
                budget = (operands + frames) * 16
                split, end = d4.reserve(pair, budget)
                self.assertEqual((split, end), (16 * operands, budget))
                left = set(range(0, split, 16))
                right = set(range(split, end, 16))
                self.assertTrue(left.isdisjoint(right))
                self.assertEqual((len(left), len(right)), (operands, frames))
                self.assertTrue(all(i % 16 == 0 and i + 16 <= budget for i in left | right))
                with self.assertRaisesRegex(ValueError, "budget exceeded"):
                    d4.reserve(pair, budget - 1)

    def test_zero_and_overflow_have_distinct_refusals(self):
        for value in (0, -1, True, 2.0):
            for pair, budget in (([1, 1], value), ([value, 1], 48), ([1, value], 48)):
                with self.assertRaisesRegex(ValueError, "invalid arena size"):
                    d4.reserve(pair, budget)
        self.assertEqual(d4.reserve([268435454, 1], 4294967295), [4294967264, 4294967280])
        for pair in ([268435455, 1], [1, 268435455], [268435456, 1], [1, 2**64]):
            with self.assertRaisesRegex(ValueError, "overflow"):
                d4.reserve(pair, 4294967295)
        with self.assertRaisesRegex(ValueError, "overflow"):
            d4.reserve([1, 1], 4294967296)
        with self.assertRaises(ValueError):
            d4.propose([])

    def test_real_call_peaks_and_valid_excess_fixture(self):
        one = [0, 2, 0, 1]
        rows = [["bump", [2, 2], [[1, 0], one, [2], [12]]]]
        for i in range(4):
            rows.append([str(i), [2, 2], [one, [1, 0], [10], [11, 2], [6, i, 2, 1], [2], [12]]])
        peaks = d2.propose(rows)
        self.assertEqual(peaks, [[2, 2], [3, 4], [4, 6], [5, 8], [6, 10]])
        self.assertEqual(d4.propose(peaks[:4])[1][1], [[32, 64], [48, 112], [64, 160], [80, 208]])
        with self.assertRaisesRegex(ValueError, "budget exceeded"):
            d4.propose(peaks)
        source, image = d4.excess()
        too_wide = d2.propose(f3.inspect(image, source))
        self.assertEqual(too_wide, [[1, 13]])
        self.assertEqual(d4.reserve(too_wide[0], 224), [16, 224])
        with self.assertRaisesRegex(ValueError, "budget exceeded"):
            d4.propose(too_wide)

    def test_cost_preserving_substitution_changes_the_frame_base(self):
        peaks = [[3, 8], [6, 7]]
        original = deepcopy(peaks)
        packet = d4.propose(peaks)
        self.assertEqual(packet, [["F3/slot16-u32/v1", 208], [peaks, [[48, 176], [96, 208]]]])
        report = dict(bounds=packet, axioms=["propext"])
        d1.audit(report, packet)
        controls = list(d4.mutations(packet))
        self.assertEqual(len({canonical(x) for x in [packet, *controls]}), 7)
        self.assertEqual(original, peaks)
        for changed in controls:
            with self.assertRaises(ValueError):
                d1.audit(report, changed)
        alternate = controls[-1][1]
        self.assertEqual(alternate[0][1], [7, 6])
        self.assertEqual(alternate[1][1], [112, 208])
        for pair in ([1, 1], [2, 2]):
            equal = d4.propose([pair])
            self.assertTrue(all(case != equal for case in d4.mutations(equal)))
        with self.assertRaises(ValueError):
            d1.audit(dict(report, axioms=["Classical.choice"]), packet)
        self.assertTrue({"tools/d4.py", "lean/D4.lean", "lean/D4Replay.lean"}.isdisjoint(native.CONSUMER_INPUTS))

    def test_measurement_tied_to_d2_subject_and_image(self):
        parent = dict(checker="1" * 64, entries=1, subject="2" * 64, image=reference("artifact", b"F3/v1\n"))
        scope = dict(parent, checker="3" * 64, parent=parent["checker"], model="F3/slot16-u32/v1", budget=208)
        rows = {"d2.replay": parent, "d4.replay": scope, "d4.controls": scope}
        d4.validate(rows)
        for key in rows:
            with self.assertRaises(ValueError):
                d4.validate({k: v for k, v in rows.items() if k != key})
        for change in (dict(entries=True), dict(subject="4" * 64), dict(checker=parent["checker"]),
                       dict(parent="5" * 64), dict(model="other"), dict(budget=208.0),
                       dict(image=reference("artifact", b"changed"))):
            with self.assertRaises(ValueError):
                d4.validate(rows | {"d4.controls": scope | change, "d4.replay": scope | change})
        with self.assertRaises(ValueError):
            d4.validate(rows | {"d4.controls": dict(scope, checker="6" * 64)})
        for bad in (dict(revision=True), dict(bytes=0), dict(kind="mapping")):
            with self.assertRaises(ValueError):
                d4.validate({k: dict(v, image=parent["image"] | bad) for k, v in rows.items()})
