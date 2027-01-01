"""Mutable split guards, endpoint priority and correspondence controls."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import mutable_checks, native, pair_program as pair, replay  # noqa: E402


class OrderedPairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inputs = mutable_checks.sources(native.ROOT)
        cls.subject = replay.identity(inputs)
        cls.source = inputs["views.rs"]
        cls.codes, packet, expected, cls.data, cls.output, _, cls.scope = pair.prepare(cls.source, cls.subject)
        cls.packet = json.loads(packet)
        cls.expected = json.loads(expected)

    def test_decisions_cover_guard_product_and_all_rust_mutations(self):
        decisions, rows = self.expected
        self.assertEqual(decisions[:9], [True, True] + [False] * 7)
        self.assertEqual(decisions[9:], [True] + [False] * 127)
        combinations = self.packet["combinations"]
        self.assertEqual(len({tuple(p.values()) for p in combinations}), 128)
        self.assertEqual(len(set(self.codes)), 9)
        self.assertEqual(self.packet["rust"][0], self.packet["rust"][1])
        for key, program in zip(pair.SITES, self.packet["rust"][2:], strict=True):
            self.assertEqual([name for name, value in program.items() if not value], [key])
        self.assertEqual(self.scope["mismatches"], [0, 0, 352, 301, 15, 15, 15, 15, 104])
        self.assertEqual(len(rows), 2278)
        self.assertEqual(self.output, b"".join(bytes(row) for row in rows))

    def test_empty_inside_touching_both_orders_and_priority(self):
        required = self.packet["rust"][0]
        for spans, mask in (((0, 4, 2, 0), 3), ((2, 0, 0, 4), 3), ((0, 1, 1, 3), 3),
                            ((1, 3, 0, 1), 3), ((1, 2, 1, 2), 1), ((0, 5, 0, 4), 2),
                            ((pair.MAX, 1, 1, pair.MAX), 0), ((4, 0, 4, 0), 3)):
            with self.subTest(spans=spans):
                self.assertEqual(pair.sequential(4, *spans), mask)
                self.assertEqual(pair.answer(required, 4, *spans), mask)

    def test_complete_source_is_pinned_outside_the_guard_sites(self):
        for old, new in ((b"checked_add", b"wrapping_add"), (b"split_at_mut(c)", b"split_at_mut(a)"),
                         (b"single(right, 0, d)", b"single(right, 0, b)"),
                         (b"self.0.as_ref()", b"self.0.take()"),
                         (b"if x <= c", b"if x <= c /* if x <= c */")):
            source = self.source.replace(old, new)
            self.assertNotEqual(source, self.source)
            with self.subTest(edit=new), self.assertRaises(ValueError):
                pair.project(source)
        with self.assertRaises(ValueError):
            pair.project(self.source + b"\n")
        with self.assertRaises(ValueError):
            list(pair.trials(self.codes[1]))

    def test_same_subject_required_even_for_equal_results(self):
        rows = {name: dict(subject=self.subject) for name in mutable_checks.PHASES}
        rows[pair.PHASE] = self.scope
        pair.validate(rows)
        for key in rows:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "stale mutable"):
                pair.validate(rows | {key: rows[key] | {"subject": "f" * 64}})
        with self.assertRaisesRegex(ValueError, "stale mutable"):
            pair.validate(rows | {pair.PHASE: self.scope | {"decisions": True}})


if __name__ == "__main__":
    unittest.main()
