"""Crossing the meter frame boundary must preserve both labels and the lease."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import meter, meter_transport as transport, native  # noqa: E402
from tools.meter_monitor import restart  # noqa: E402
from tools.meter_transport import header, finish, observations  # noqa: E402


def history(*events, mode="exact"):
    raw = observations(events, mode)
    return [tuple(raw[k:k+11]) for k in range(0, len(raw), 11)]


class MeterTransport(unittest.TestCase):
    def test_future_header_cannot_cross_a_restart(self):
        events = (header(), restart(), finish())
        self.assertEqual(history(*events)[-1], (2, 0, 1, 3, 0, 0, 0, 0, 0, 0, 0))
        self.assertEqual(history(*events, mode="retained")[-1][:2], (1, 7))
        for bad in (restart(ready=False), restart(granted=False), restart(expires=2)):
            row = history(header(), bad)[-1]
            self.assertEqual(row, (2, 0, 1, 2, 0, 0, 0, 0, 0, 0, 0))

    def test_header_replacement_is_inert_even_for_tag_zero(self):
        rows = history(restart(), header(), header(tag=0), finish(data=0))
        self.assertEqual(rows[1], (3, 0, 1, 2, 4, 0, 0, 1, 1, 0, 1))
        self.assertEqual(rows[2], (3, 0, 1, 2, 4, 0, 0, 1, 1, 0, 0))
        self.assertEqual(rows[-1][:7], (1, 0, 1, 3, 4, 1, 0))
        self.assertEqual(observations([]), b"")

    def test_both_labels_and_presence_are_required(self):
        for prefix, mode in (([header(2)], "epoch"), ([header(slot=1)], "slot"), ([], "missing")):
            events = (restart(), *prefix, finish())
            self.assertEqual(history(*events)[-1][:2], (2, 0))
            self.assertNotEqual(history(*events, mode=mode)[-1][:2], (2, 0))

    def test_sample_at_completion_and_preserve_observed_high_marks(self):
        for late in (finish(tick=4), finish(granted=False), finish(ready=False)):
            self.assertEqual(history(restart(), header(), late)[-1][4:], (0,) * 7)
        rows = history(restart(), header(), finish(epoch=7, tick=8), restart(7, 9, 10), restart(8, 10, 11))
        self.assertEqual(rows[2][2:7], (7, 8, 0, 0, 0))
        self.assertEqual(rows[3][:2], (2, 0))
        self.assertEqual(rows[4][:2], (1, 0))

    def test_no_hidden_retained_state_after_device_error(self):
        events = (restart(), header(tag=255), finish())
        self.assertEqual(history(*events)[-1][:7], (0, 0, 1, 3, 4, 1, 0))
        self.assertNotEqual(history(*events)[-1][7:], history(*events, mode="reuse")[-1][7:])
        self.assertEqual(history(*events, header(slot=1), finish(1))[-1][:2], (1, 7))

    def test_slot_256_cannot_reopen_slot_zero(self):
        events = (restart(), *(x for n in range(256) for x in (header(slot=n), finish(n, 1))))
        rows = history(*events, header(), finish())
        self.assertEqual(rows[-3][:7], (1, 255, 1, 3, 4, 0, 1))
        self.assertEqual(rows[-1][:2], (2, 0))

    def test_exact_input_and_controls(self):
        inputs, data, baseline, controls, scope = transport.prepare(native.ROOT)
        self.assertEqual((scope["cases"], scope["events"], scope["headers"]), (2206, 9333, 2802))
        self.assertEqual(len(data), 2 * 2206 + 8 * 9333)
        self.assertEqual(len(baseline), 11 * 9333)
        self.assertEqual(len(set([baseline] + [o for _, o in controls])), 6)
        with patch.object(transport, "FENCE", "0" * 64), self.assertRaisesRegex(ValueError, "unapproved"):
            transport.prepare(native.ROOT)
        with patch.object(transport, "cases", return_value=[()]), self.assertRaises(ValueError):
            transport.prepare(native.ROOT)
        for key in ("traces", "edits", "headers", "program", "monitor"):
            row = dict(fragments=dict(scope, **{key: None}), program=scope["monitor"],
                       device=meter.device_id(inputs))
            with self.assertRaisesRegex(ValueError, "detached"):
                transport.validate({"e3.rust": row})

    def test_no_unknown_operation_or_policy(self):
        with self.assertRaisesRegex(ValueError, "fragment operation"):
            observations([(0, 0, 0, 0, 3, 0, 0, 0)])
        with self.assertRaisesRegex(ValueError, "fragment policy"):
            observations([], "unknown")


if __name__ == "__main__":
    unittest.main()
