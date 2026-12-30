"""Cross-check guarded resource proposals and both independent artifact bindings."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a6, d1, d3, f3, native  # noqa: E402
from tools.evidence import canonical, reference  # noqa: E402


def extract(body):
    source = f"fn limit(x:u8,cap:u8)->u8{{{body}}}"
    return a6.extract({"lib.rs": source.encode()}, ["limit"])["program"]


class GuardedBounds(unittest.TestCase):
    def test_expensive_fallthrough_releases_two_callees_in_sequence(self):
        leaf = ["bump", [2, 2], [[1, 0], [0, 2, 0, 1], [2], [7, 2], [1, 0], [12]]]
        call = [[10], [11, 2], [6, 0, 2, 1]]
        body = ["skip", [2, 1, 2], [[1, 0], [5], [1, 1], [8], [1, 1], *call, *call, [9], [12]]]
        self.assertEqual(d3.propose([leaf, body]), [[[5, 1], [2, 3]], [[19, 6], [2, 6]]])
        with self.assertRaises(ValueError):
            d3.propose([body])

    def test_equivalent_source_and_equal_resource_image_are_different_controls(self):
        rows = extract("if x>cap{return cap;} x")
        conditional = extract("if x>cap{cap}else{x}")
        entries = [["limit", [2, 2, 2], [[1, 0], [1, 1], [4], [5], [1, 1], [8], [1, 0], [9], [12]]]]
        original = deepcopy(entries)
        alternate, changed = d3.substitutions(rows, entries)
        self.assertNotEqual(alternate, rows)
        self.assertEqual(alternate, conditional)
        self.assertEqual(entries, original)
        self.assertEqual(changed[0][2][:2], [[1, 1], [1, 0]])
        self.assertEqual(f3.inspect(f3.HEADER + canonical(changed), rows), changed)
        bounds = d3.propose(entries)
        self.assertEqual(bounds, [[[5, 0], [2, 3]]])
        self.assertEqual(d3.propose(changed), bounds)
        self.assertNotEqual(d3.packet(alternate, bounds), d3.packet(rows, bounds))
        for source, target in ((conditional, entries), (rows, changed)):
            with self.assertRaises(ValueError):
                d3.substitutions(source, target)

    def test_packet_and_report_bind_every_metric_without_authority(self):
        self.assertNotIn("tools/d3.py", native.CONSUMER_INPUTS)
        rows = extract("if x>cap{return cap;} x")
        bounds = [[[5, 0], [2, 3]]]
        data = d3.packet(rows, bounds)
        self.assertEqual(json.loads(data), dict(program=rows, bounds=bounds))
        with self.assertRaises(ValueError):
            d3.packet(["x" * native.MAX_PACKET], bounds)
        report = dict(bounds=bounds, axioms=["propext"])
        d1.audit(report, bounds)
        for group in range(2):
            for component in range(2):
                bad = deepcopy(bounds)
                bad[0][group][component] += 1
                with self.assertRaises(ValueError):
                    d1.audit(report, bad)
        with self.assertRaises(ValueError):
            d1.audit(report | dict(approved=True), bounds)

    def test_linked_measurement_scope(self):
        source = dict(subject="a" * 64, image=reference("artifact", b"F3/v1\n"), entries=1)
        scope = dict(source, checker="b" * 64)
        measurements = {"a6.corpus": dict(subject=source["subject"]), "a6.replay": source,
                        "d3.controls": scope, "d3.replay": scope}
        d3.validate(measurements)
        for name in ("d3.controls", "d3.replay"):
            with self.assertRaises(ValueError):
                d3.validate({k: v for k, v in measurements.items() if k != name})
            for change in (dict(checker="c" * 64), dict(subject="d" * 64), dict(entries=True),
                           dict(image=reference("artifact", b"changed"))):
                with self.assertRaises(ValueError):
                    d3.validate(measurements | {name: scope | change})
        with self.assertRaises(ValueError):
            d3.validate(measurements | {"a6.corpus": dict(subject="d" * 64)})
        malformed = source | dict(image=source["image"] | dict(revision=True))
        bad_scope = scope | malformed
        with self.assertRaises(ValueError):
            d3.validate(measurements | {"a6.replay": malformed, "d3.controls": bad_scope, "d3.replay": bad_scope})
