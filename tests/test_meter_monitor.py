"""E3 withdrawals, restart fencing and replay scope."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import meter, meter_monitor as monitor, meter_transport, native  # noqa: E402
from tools.meter_monitor import observations, restart, send  # noqa: E402


def replies(*events):
    data = observations(events)
    return [tuple(data[i:i + 2]) for i in range(0, len(data), 7)]


class MeterMonitorTests(unittest.TestCase):
    def test_expiry_is_exclusive_at_use(self):
        events = (restart(), send(tick=4))
        self.assertEqual(observations(events)[-7:], bytes((2, 0, 1, 4, 0, 0, 0)))
        self.assertEqual(observations(events, stale=True)[-7:], bytes((1, 7, 1, 4, 4, 1, 0)))
        self.assertEqual(replies(restart(), send(tick=2), send(1)), [(1, 0), (1, 7), (1, 14)])

    def test_closed_initially_and_after_bad_restart(self):
        self.assertEqual(replies(send(epoch=0, tick=0)), [(2, 0)])
        for bad in (restart(epoch=0), restart(expires=2), restart(granted=False), restart(ready=False)):
            self.assertEqual(replies(bad, send()), [(2, 0)] * 2)

    def test_no_retry_even_when_evidence_recovers(self):
        for bad in (send(0), send(2), send(1, epoch=0), send(1, tick=2), send(1, ready=False),
                    send(1, granted=False), restart(tick=3)):
            self.assertEqual(replies(restart(), send(), bad, send(1), restart(tick=3),
                                     restart(2, 3), send(epoch=2)),
                             [(1, 0), (1, 7), (2, 0), (2, 0), (2, 0), (1, 0), (1, 7)])

    def test_failed_attempts_retain_highest_tick_and_epoch(self):
        self.assertEqual(replies(restart(), send(epoch=7, tick=9), restart(2, 10, 12),
                                 restart(8, 9, 12), restart(8, 10, 12), restart(9, 10, 12)),
                         [(1, 0), (2, 0), (2, 0), (2, 0), (2, 0), (1, 0)])

    def test_invalid_is_an_error_not_withdrawal_and_reset_does_not_renew(self):
        self.assertEqual(replies(restart(), send(), send(1, 0, 1), send(2, 0, 0),
                                 send(3, tick=4)), [(1, 0), (1, 7), (0, 7), (1, 0), (2, 0)])

    def test_finite_driver_reaches_last_slot_without_wraparound(self):
        history = (restart(), *(send(n, data=1) for n in range(256)), send())
        self.assertEqual(observations(history)[-14:], bytes((1, 255, 1, 3, 4, 0, 1, 2, 0, 1, 3, 0, 0, 0)))
        cases = list(monitor.cases())
        self.assertIn(history, cases)
        self.assertEqual((len(cases), sum(map(len, cases))), (2750, 11253))
        self.assertLessEqual(sum(len(monitor.encode(c)) for c in cases), native.MAX_PACKET)

    def test_both_polarities_required(self):
        result, refuted = (dict(root=root, axioms=["propext"]) for root in ("Replay.monitor", "Replay.stale"))
        linked, failed = (dict(root=root, axioms=["propext"]) for root in ("Replay.fenced", "Replay.retained"))
        monitor.audit([result, refuted, linked, failed])
        for bad in ([], [linked], [failed, linked], [linked, linked],
                    [linked, dict(failed, axioms=["Quot.sound"])]):
            with self.assertRaises(ValueError):
                monitor.audit([result, refuted, *bad])
        for bad in ([result], [refuted, result], [result, result], [dict(result, safe=True), refuted],
                    [result, dict(refuted, axioms=["Classical.choice"])]):
            with self.assertRaises(ValueError):
                monitor.audit([*bad, linked, failed])

    def test_measurement_requires_shared_device_and_proof_packet(self):
        inputs, _, _, _, scope = meter_transport.prepare(native.ROOT)
        device = meter.device_id(inputs)
        rows = {"e1.traces": dict(packet="a" * 64), "e1.rust": dict(device=device),
                "e3.monitor": dict(packet="a" * 64, checker=monitor.checker(native.ROOT / "lean"),
                                   controls=2, roots=list(monitor.ROOTS)),
                "e3.rust": dict(device=device, program=scope["monitor"], fragments=scope,
                                expected="e" * 64, stale="f" * 64,
                                input="0" * 64, cases=2750, attempts=11253)}
        monitor.validate(rows)
        for phase in rows:
            with self.assertRaises(ValueError):
                monitor.validate({k: v for k, v in rows.items() if k != phase})
        for phase, key, value in (("e3.monitor", "packet", "c" * 64), ("e3.monitor", "controls", True),
                                  ("e3.monitor", "checker", "e" * 64), ("e3.monitor", "controls", 1),
                                  ("e3.monitor", "roots", list(monitor.ROOTS[:2])),
                                  ("e3.rust", "fragments", None), ("e3.rust", "device", "a" * 64), ("e3.rust", "attempts", 11252),
                                  ("e3.rust", "stale", "e" * 64)):
            with self.assertRaises(ValueError):
                monitor.validate({**rows, phase: {**rows[phase], key: value}})
