"""Absent loans, empty live spans and out-of-bounds reads are different observations."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, shared_views as views  # noqa: E402


class SharedViews(unittest.TestCase):
    def test_empty_end_invalid_extent_and_delayed_mutation(self):
        self.assertEqual(views.oracle(0, 0, 0, 0, 1, 0, 1), bytes([1, 0, 0, 0, 1, 0, 0, 1, 0]))
        self.assertEqual(views.oracle(2, 2, 0, 1, 2, 2, 0), bytes([1, 0, 0, 0, 0, 0, 0, 3, 22, 1, 0]))
        self.assertEqual(views.oracle(2, 0, 2, 1, 1, 0, 0), bytes([2, 3, 2, 22, 2, 22, 1, 249, 22, 2, 249]))
        self.assertEqual(views.oracle(2, 0, 2, 1, 1, 0, 1), bytes([2, 3, 2, 22, 2, 3, 1, 249, 22, 2, 249]))

    def test_every_bounded_pair_and_return_order(self):
        inputs, expected = views.corpus()
        self.assertEqual(len(inputs), 7 * 24400)
        orders = set()
        offset = 0
        for pos in range(0, len(inputs), 7):
            case = inputs[pos:pos + 7]
            self.assertNotIn(case, orders)
            orders.add(case)
            n, *coordinates, order = case
            self.assertLessEqual(n, 4)
            self.assertLessEqual(max(coordinates), n + 1)
            self.assertLessEqual(order, 1)
            record = expected[offset:offset + 9 + n]
            self.assertEqual(record[4:6], record[0:2] if order else record[2:4])
            offset += 9 + n
        self.assertEqual(offset, len(expected))
        self.assertEqual(len(orders), sum(2 * (n + 2)**5 for n in range(5)))
        with patch.object(views, "cases", return_value=[]), self.assertRaises(ValueError):
            views.corpus()

    def test_require_the_precise_compiler_rejection(self):
        def diagnostic(**changes):
            return json.dumps({"$message_type": "diagnostic", "level": "error", **changes}).encode() + b"\n"

        site = dict(file_name="control.rs", is_primary=True, line_start=7)
        code = dict(code="E0502")
        primary = diagnostic(code=code, spans=[site])
        summary = diagnostic(message="aborting due to 1 previous error", spans=[])
        views.rejection(1, primary + summary, "E0502")
        for status, data, expected in ((2, primary + summary, "E0502"), (1, primary + summary, "E0505"),
                                       (1, primary + summary, "valid"), (1, primary, "E0502"),
                                       (1, primary * 2 + summary, "E0502"), (1, b"", "E0502")):
            with self.assertRaises(ValueError):
                views.rejection(status, data, expected)
        for change in (dict(file_name="views.rs"), dict(is_primary=False), dict(line_start=6)):
            with self.assertRaises(ValueError):
                views.rejection(1, diagnostic(code=code, spans=[site | change]) + summary, "E0502")

    def test_success_or_timeout_cannot_satisfy_a_negative_case(self):
        with TemporaryDirectory() as tmp:
            def unexpected(args, **kwargs):
                args[-1].write_bytes(b"compiled")

            with patch.object(native, "run_tool", side_effect=unexpected), self.assertRaisesRegex(ValueError, "compiled"):
                views.check_controls(Path(tmp), {})
            with patch.object(native, "run_tool", side_effect=subprocess.TimeoutExpired("rustc", 1)), \
                    self.assertRaises(subprocess.TimeoutExpired):
                views.check_controls(Path(tmp), {})

    def test_checker_scope_and_input_paths(self):
        labels = ["valid", "E0502", "E0505", "E0382", "E0515"]
        scope = dict(trials=24400, subject="1" * 64, corpus="2" * 64, expected="3" * 64, controls=labels)
        phases = {name: scope for name in ("borrow.model", "borrow.rust", "borrow.controls")}
        views.validate(phases)
        for name in phases:
            with self.assertRaises(ValueError):
                views.validate({k: v for k, v in phases.items() if k != name})
            for change in (dict(trials=1), dict(controls=labels[:-1]), dict(corpus="9" * 64)):
                with self.assertRaises(ValueError):
                    views.validate(phases | {name: scope | change})
        paths = {f"lean/{name}.lean" for name in views.MODEL} | {"tools/shared_views.py"}
        paths.update("profiles/borrow/" + name for name in views.RUST)
        self.assertTrue(paths.isdisjoint(native.CONSUMER_INPUTS))
