"""Mutation checks for a single I1 sample, including the first repetition."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a1, measurement_scope as scope, native  # noqa: E402


def sample(n=3):
    source = dict(entries=n, subject="a"*64)
    proof = dict(source, packet="b"*64)
    stack = dict(proof, checker="c"*64, stack="d"*64)
    machine = dict(entries=n, packet=proof["packet"], stack=stack["stack"], machine="e"*64, checker="f"*64)
    rows = {
        "a1.produce": source, "a1.replay": proof, "f1.lower": stack.copy(), "f1.replay": stack,
        "f4.lower": dict(machine, pairs=(n+2)*a1.PAIRS), "f4.controls": machine.copy(), "f4.replay": machine,
        "m0.cold": dict(packet="0"*64), "e1.traces": dict(packet="0"*64, controls=3),
        "e1.rust": dict(frames=1, program="1"*64, input="2"*64, expected="3"*64),
        "f3.mutations": dict(subject="4"*64), "f3.replay": dict(subject="4"*64),
    }
    for profile, key in (("a5", "4"), ("a6", "5")):
        rows[profile + ".extract"] = dict(entries=n)
        rows[profile + ".replay"] = dict(entries=n, subject=key*64)
        rows[profile + ".corpus"] = dict(cases=2, subject=key*64)
    return rows


class ScopeTests(unittest.TestCase):
    def test_dynamic_inventories_and_distinct_checkers(self):
        for size in (1, 3, 17):
            rows = sample(size)
            before = deepcopy(rows)
            scope.validate(rows)
            self.assertEqual(rows, before)
        self.assertNotIn("tools/measurement_scope.py", native.CONSUMER_INPUTS)

    def test_every_required_measurement_and_dimension(self):
        rows = sample(1)
        for phase, details in rows.items():
            missing = rows.copy()
            del missing[phase]
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                scope.validate(missing)
            for key, value in details.items():
                for change in ([True, 0, float(value)] if type(value) is int else [None, "X"*64, ""]):
                    with self.subTest(phase=phase, key=key, change=change), self.assertRaises(ValueError):
                        scope.validate({**rows, phase: {**details, key: change}})

    def test_well_formed_substitutions(self):
        rows = sample()
        for phase, details in rows.items():
            if phase == "e1.rust":
                continue
            for key, value in details.items():
                if key == "cases":
                    continue
                new = value + 1 if type(value) is int else "9"*64
                with self.subTest(phase=phase, key=key), self.assertRaises(ValueError):
                    scope.validate({**rows, phase: {**details, key: new}})

    def test_complete_frame_controls_alone_miss_the_stream_rejection(self):
        rows = sample()
        rows["e1.traces"]["controls"] = 2
        with self.assertRaisesRegex(ValueError, "missing E1 trace controls"):
            scope.validate(rows)

    def test_consistent_downstream_swap_still_disagrees_with_parent(self):
        for phases, key in ((("f4.lower", "f4.replay", "f4.controls"), "stack"),
                            (("f1.lower", "f1.replay", "f4.lower", "f4.replay", "f4.controls"), "packet"),
                            (("f3.mutations", "f3.replay"), "subject")):
            rows = sample()
            for phase in phases:
                rows[phase][key] = "8"*64
            with self.subTest(key=key), self.assertRaises(ValueError):
                scope.validate(rows)
