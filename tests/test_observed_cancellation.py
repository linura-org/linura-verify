"""Rust cancellation traces need exact acknowledgements, settlement and retained queue contents."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import observed_cancellation as observed  # noqa: E402


class Workers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plans = observed.schedules()
        cls.transcript = observed.reference(cls.plans)
        cls.baseline = observed.model.corpus()
        cls.extra = observed.compare(cls.plans, cls.transcript, cls.baseline)

    def test_schedule_coverage_and_real_reference(self):
        self.assertEqual(len(self.plans), 1740)
        data = observed.encode(self.plans)
        self.assertEqual(len(data), 17400)
        self.assertEqual(len({data[i:i+10] for i in range(0, len(data), 10)}), 1740)
        for capacity, xs in self.plans:
            self.assertIn(capacity, (1, 2))
            self.assertTrue(all(call["reply"] is None for call in xs))
        self.assertEqual(len(self.transcript), 20880)
        self.assertEqual(len(self.extra), 585)
        self.assertTrue(all(result["queue"] is not None for _, _, result in self.extra[:580]))
        self.assertTrue(any(result["queue"] == [0, 0] for _, _, result in self.extra[:580]))
        self.assertEqual({key for key, _, result in self.extra if result["queue"] is None},
                         {"empty", "removed", "full", "accepted", "withdrawn"})

    def test_exact_framing_ack_and_residual_even_with_duplicate_writes(self):
        # Every byte in an equal-value history is checked. A changed receipt
        # can preserve the visible queue and still be the wrong cancellation.
        for index in (0, 117, 1159, 1160, 1491, 1739):
            original = self.transcript[12*index:12*index+12]
            for offset in range(12):
                changed = bytearray(original)
                changed[offset] ^= 1
                with self.subTest(index=index, offset=offset), self.assertRaises(ValueError):
                    observed.decode(index, self.plans[index], bytes(changed))
        for bad in (self.transcript[:-1], self.transcript + b"x", bytearray(self.transcript)):
            with self.assertRaises(ValueError):
                observed.compare(self.plans, bad, self.baseline)

    def test_every_late_reply_is_mandatory(self):
        for index, (_, calls) in enumerate(self.plans):
            for call in calls:
                if call["turn"] is not None and call["cancel"] is not None:
                    changed = bytearray(self.transcript[12*index:12*index+12])
                    changed[call["finish"] + 2] = 4
                    with self.assertRaises(ValueError):
                        observed.decode(index, self.plans[index], bytes(changed))

    def test_reject_out_of_domain_and_wrong_rejected_item(self):
        for code, item in ((7, 0), (6, 1), (10, 0), (255, None), (6, None)):
            with self.assertRaises(ValueError):
                observed.reply(code, item)

    def test_bad_baseline_and_unrelated_measurement_fail(self):
        with self.assertRaises(ValueError):
            observed.compare(self.plans, self.transcript, self.baseline[1:])
        scope = observed.measurement(observed.inputs(), observed.encode(self.plans), self.transcript, self.extra)
        measurement = dict.fromkeys(observed.PHASES, scope)
        observed.validate(measurement)
        for key in ("subject", "events", "transcript", "extra", "schedules", "refusals"):
            changed = dict(scope, **{key: "0" * 64})
            with self.assertRaises(ValueError):
                observed.validate(dict.fromkeys(observed.PHASES, changed))
        with self.assertRaises(ValueError):
            observed.validate({observed.PHASES[0]: scope})
