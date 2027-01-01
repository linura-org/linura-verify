"""Synthetic schedules and worker failure controls. Actual calibration requires the pinned Lean archive."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import h2, h5, h5_workers  # noqa: E402


def start(worker, offset):
    return dict(worker=worker, offset_ns=offset)


class Workers(unittest.TestCase):
    def setUp(self):
        self.plan, self.goals = h5_workers.freeze({"checker": b"data"}, b"script")
        self.plan["budget"].update(elapsed_ns=20, proof_bytes=18)
        self.replays = {}
        attempts = []
        for provider, number, reason in (("original", 1, "checked"), ("revised", 1, "invalid"),
                                         ("revised", 2, "checked")):
            goal = self.goals[provider]
            packet = sha256(bytes([number])).hexdigest()
            self.replays[(self.plan["checker"], self.plan["contract"], goal, packet)] = reason, 6
            attempts.append(dict(number=number, packet=packet, reason=reason, status=h5.OUTCOMES[reason],
                                 proof_bytes=6, elapsed_ns=5, replay_ns=3, goal=goal,
                                 inference_tokens=0, inference_microusd=0))
        record = dict(format=h5.FORMAT, context=deepcopy(self.plan), strategy="scripted", attempts=attempts,
                      elapsed_ns=19, human_effort_ns=None)
        self.serial = dict(record=record, starts=[start(0, 1), start(0, 7), start(0, 12)])
        self.pair = dict(record=dict(deepcopy(record), elapsed_ns=13),
                         starts=[start(0, 1), start(1, 0), start(1, 6)])

    def report(self):
        return h5.compare_workers(self.serial, self.pair, expected=self.plan, replays=self.replays,
                                  calibration=True)

    def test_worker_union_and_exact_expenses(self):
        report = self.report()
        self.assertTrue(report["overlap_observed"])
        self.assertFalse(h5.can_claim_productivity(report))
        for width, active, overlap, idle in (("serial", 15, 0, 4), ("parallel", 11, 4, 2)):
            row = report[width]
            self.assertEqual((row["active_ns"], row["simultaneous_ns"], row["overhead_ns"]),
                             (active, overlap, idle))
            self.assertEqual((row["worker_ns"], row["replay_ns"], row["repair"]["elapsed_ns"]), (15, 9, 5))
            self.assertEqual((row["proof_bytes"], row["checked_proof_bytes"]), (18, 12))
            self.assertEqual(row["failures_by_reason"], {"invalid": 1})
            self.assertEqual(row["checked_rate"], "2/2")

    def test_slots_alone_do_not_mean_overlap(self):
        self.pair = deepcopy(self.serial)
        self.pair["starts"][0]["worker"] = 1
        self.assertFalse(self.report()["overlap_observed"])

    def test_incomplete_or_impossible_intervals(self):
        for starts in ([], [start(0, 1)] * 3, [start(0, 1), start(1, 0), start(0, 4)],
                       [start(1, 5), start(0, 1), start(1, 10)],  # valid but beyond wall
                       [start(0, 6), start(1, 1), start(0, 0)],  # reversed goal and worker
                       [start(0, 6), start(1, 1), start(0, 1)]):
            self.pair["starts"] = starts
            with self.subTest(starts=starts), self.assertRaises(ValueError):
                self.report()

    def test_invisible_parallel_retry_forbidden_even_on_other_slot(self):
        self.pair["starts"] = [start(0, 0), start(1, 3), start(0, 6)]
        with self.assertRaisesRegex(ValueError, "retry"):
            self.report()

    def test_bad_clocks_and_slots(self):
        for sample, slots in ((self.serial, 1), (self.pair, 2)):
            original = sample["starts"][0]
            for bad in (start(True, 1), start(0, False), start(-1, 1), start(slots, 1), start(0, 0.5),
                        start(0, -1), start(0, 2**64), dict(original, claimed=True), None):
                sample["starts"][0] = bad
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    self.report()
            sample["starts"][0] = original

    def test_parallelism_cannot_hide_work_from_budget(self):
        rows = self.pair["record"]["attempts"]
        rows[0]["elapsed_ns"] = 11
        with self.assertRaisesRegex(ValueError, "aggregate"):
            self.report()
        rows[0].update(elapsed_ns=5, inference_tokens=1)
        with self.assertRaisesRegex(ValueError, "budget"):
            self.report()
        rows[0]["inference_tokens"] = 0
        self.pair["record"]["elapsed_ns"] = 21
        with self.assertRaisesRegex(ValueError, "budget"):
            self.report()

    def test_missing_replay_or_goal_and_changed_contract(self):
        with patch.dict(self.replays, {}, clear=True), self.assertRaisesRegex(ValueError, "replay"):
            self.report()
        with patch.dict(self.pair["record"]["context"], seed="drift"), self.assertRaisesRegex(ValueError, "differ"):
            self.report()
        self.pair["record"]["attempts"].pop(0)
        self.pair["starts"].pop(0)
        with self.assertRaisesRegex(ValueError, "missing frozen"):
            self.report()

    def test_unresolved_goals_stay_in_denominator(self):
        for reason in ("timeout", "error", "unsupported"):
            self.pair["record"]["attempts"][-1].update(reason=reason, status=reason, packet=None,
                                                       proof_bytes=0, replay_ns=0)
            report = self.report()["parallel"]
            self.assertEqual(report["checked_rate"], "1/2")
            self.assertEqual(report["unresolved_by_reason"], {reason: 1})
            self.assertFalse(report["complete"])

    def test_calibration_scope_and_serial_contract(self):
        with self.assertRaisesRegex(ValueError, "held-out"):
            h5.compare_workers(self.serial, self.pair, expected=self.plan, replays=self.replays)
        with self.assertRaisesRegex(ValueError, "strategy"):
            h5.calibrate([self.serial["record"]], expected=self.plan, replays=self.replays)
        for plan in (self.plan, self.serial["record"]["context"], self.pair["record"]["context"]):
            plan.update(held_out=True, strategies=["automated"])
        for sample in (self.serial, self.pair):
            sample["record"]["strategy"] = "automated"
        self.assertTrue(h5.compare_workers(self.serial, self.pair, expected=self.plan,
                                           replays=self.replays)["diagnostic_only"])

    def test_checker_and_producer_identities(self):
        before, _ = h5_workers.freeze({"checker": b"data"}, b"script")
        after, _ = h5_workers.freeze({"checker": b"new"}, b"script")
        script, _ = h5_workers.freeze({"checker": b"data"}, b"new")
        self.assertNotEqual(before["contract"], after["contract"])
        self.assertNotEqual(before["seed"], script["seed"])
        self.assertEqual(before["checker"], script["checker"])

    def test_worker_errors_cannot_publish_partial_report(self):
        with TemporaryDirectory() as root, patch.object(h5_workers, "search", side_effect=TimeoutError), \
                patch.object(h5_workers, "recheck") as recheck:
            with self.assertRaises(TimeoutError):
                h5_workers.collect(Path(root), 2, None, None, b"", {}, self.plan, self.goals)
            self.assertFalse(list(Path(root).iterdir()))
            recheck.assert_not_called()
        with patch.object(h5_workers.suite, "workers", return_value=1), self.assertRaisesRegex(ValueError, "capacity"):
            h5_workers.experiment(None, None)

    def test_worker_free_replay_requires_real_packet_and_same_witness(self):
        row = dict(hint=[6, 6], goal=self.goals["revised"], packet=sha256(h2.SEED).hexdigest(),
                   proof_bytes=len(h2.SEED), reason="preservation", witness=0)
        with TemporaryDirectory() as root, patch.object(h5_workers, "consumer") as consumer:
            def check():
                h5_workers.recheck(Path(root), None, None, {}, self.plan, self.goals, [row])

            consumer.return_value = None, lambda packet, timeout: ("preservation", 1), {}
            with self.assertRaisesRegex(ValueError, "disagreement"):
                check()
            consumer.return_value = None, lambda packet, timeout: ("preservation", 0), {}
            check()
            row["hint"] = [2, 2]
            with self.assertRaisesRegex(ValueError, "packet"):
                check()
