"""Synthetic diagnostic records. No human, AI or productivity measurements."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, h1, h5, h5_calibration, native  # noqa: E402


def digest(number):
    return f"{number:064x}"


class H5Tests(unittest.TestCase):
    def setUp(self):
        self.goals = [digest(1), digest(2)]
        self.context = dict(goals=self.goals, checker=digest(9), contract=digest(10),
                            seed="held-out-v1", held_out=True, strategies=["ai", "automated", "human"],
                            budget=dict(elapsed_ns=100, proof_bytes=100, inference_tokens=20,
                                        inference_microusd=30))
        self.replays = {}
        self.records = [self.record(name) for name in self.context["strategies"]]

    def attempt(self, index, number=1, reason="checked"):
        packet = digest(20 + index if reason == "checked" else 30)
        goal = self.goals[index]
        status = h5.OUTCOMES[reason]
        if status in ("checked", "failed"):
            self.replays[(digest(9), digest(10), goal, packet)] = reason, 10
        else:
            packet = None
        return dict(goal=goal, number=number, status=status, reason=reason, elapsed_ns=4 + index,
                    replay_ns=2 if packet else 0, proof_bytes=10 if packet else 0, packet=packet,
                    inference_tokens=0, inference_microusd=0)

    def record(self, name):
        return dict(format=h5.FORMAT, context=deepcopy(self.context), strategy=name,
                    attempts=[self.attempt(0), self.attempt(1)], elapsed_ns=17, human_effort_ns=None)

    def compare(self):
        return h5.compare(self.records, expected=self.context, replays=self.replays)

    def test_matched_strategies_produce_diagnostic_metrics(self):
        self.records[-1]["human_effort_ns"] = 6
        result = self.compare()
        self.assertEqual(result["strategies"]["human"]["checked_rate"], "2/2")
        self.assertEqual(result["strategies"]["human"]["human_effort_ns"], 6)
        self.assertIsNone(result["strategies"]["ai"]["human_effort_ns"])
        self.assertTrue(result["strategies"]["ai"]["complete"])
        self.assertEqual(result["strategies"]["ai"]["median_goal_ns"], "9/2")
        self.assertFalse(h5.can_claim_productivity(result))
        with self.assertRaises(ValueError):
            h5.can_claim_productivity(dict(result, diagnostic_only=False))

    def test_failure_retention_and_retry_cost(self):
        failed = dict(self.attempt(0, reason="kernel"), inference_tokens=5, inference_microusd=7)
        self.records[0]["attempts"] = [failed, self.attempt(0, 2), self.attempt(1, reason="timeout")]
        row = self.compare()["strategies"]["ai"]
        self.assertEqual((row["checked_rate"], row["attempts"], row["retries"]), ("1/2", 3, 1))
        self.assertEqual(row["failures_by_reason"], {"kernel": 1, "timeout": 1})
        self.assertEqual(row["unresolved_by_reason"], {"timeout": 1})
        self.assertEqual((row["overhead_ns"], row["repair"]["elapsed_ns"], row["replay_ns"]), (4, 4, 4))
        self.assertEqual((row["proof_bytes"], row["checked_proof_bytes"]), (20, 10))
        self.assertEqual(row["per_checked"]["inference_microusd"], "7/1")
        self.assertEqual(row["inference_tokens"], 5)
        self.assertFalse(row["complete"])

    def test_zero_success_has_no_per_checked_cost(self):
        self.records[0]["attempts"] = [self.attempt(0, reason="error"), self.attempt(1, reason="unsupported")]
        row = self.compare()["strategies"]["ai"]
        self.assertEqual(row["checked_rate"], "0/2")
        self.assertEqual(row["failed"], 2)
        self.assertTrue(all(v is None for v in row["per_checked"].values()))

    def test_consumer_pins_even_if_every_record_drifted(self):
        for changed in (dict(checker=digest(55)), dict(contract=digest(56)), dict(held_out=False),
                        dict(seed="other"), dict(goals=[digest(7)]),
                        dict(budget=dict(self.context["budget"], elapsed_ns=101))):
            for record in self.records:
                record["context"] = dict(self.context, **changed)
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.compare()
        self.context["held_out"] = False
        with self.assertRaisesRegex(ValueError, "held-out"):
            self.compare()

    def test_record_cannot_supply_replay_decision(self):
        saved = self.records[0]["attempts"][0]
        for change in (dict(status="failed", reason="axiom"), dict(proof_bytes=9),
                       dict(packet=digest(99)), dict(packet=None), dict(proof_bytes=0), dict(replay_ns=0)):
            self.records[0]["attempts"][0] = dict(saved, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.compare()
        self.records[0]["attempts"][0] = saved
        self.replays.clear()
        with self.assertRaisesRegex(ValueError, "replay disagreement"):
            self.compare()

    def test_missing_duplicate_and_forbidden_retry(self):
        first, second = self.records[0]["attempts"]
        for attempts in ([], [first], [first, first], [first, dict(second, number=2)],
                         [first, dict(first, number=2), second], [first] * (h5.MAX_ATTEMPTS + 1),
                         [self.attempt(0, reason="timeout"), dict(first, number=2), second]):
            self.records[0]["attempts"] = attempts
            with self.assertRaises(ValueError):
                self.compare()

    def test_total_budget_includes_retries_and_overhead_and_permits_zero_inference(self):
        self.context["budget"].update(inference_tokens=0, inference_microusd=0, proof_bytes=20, elapsed_ns=17)
        self.records = [self.record(s) for s in self.context["strategies"]]
        self.compare()
        self.records[0]["elapsed_ns"] = 18
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.compare()
        self.records[0]["elapsed_ns"] = 8
        with self.assertRaisesRegex(ValueError, "omitted"):
            self.compare()
        self.records[0]["elapsed_ns"] = 17
        self.records[0]["attempts"] = [self.attempt(0, reason="axiom"), self.attempt(0, 2), self.attempt(1)]
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.compare()

    def test_total_inference_budget(self):
        for key in ("inference_tokens", "inference_microusd"):
            for attempt in self.records[0]["attempts"]:
                attempt[key] = self.context["budget"][key] // 2 + 1
            with self.assertRaisesRegex(ValueError, "exceeds"):
                self.compare()
            self.records[0] = self.record("ai")

    def test_wrong_outcome_and_malformed_counters(self):
        original = self.records[0]["attempts"][0]
        for change in (dict(reason="timeout"), dict(reason="timeout", status="error"),
                       dict(reason=[]), dict(goal=[]), dict(status=[]), dict(number=True),
                       dict(elapsed_ns=-1), dict(inference_tokens=1.0), dict(proof_bytes=2**63),
                       dict(replay_ns=10), dict(extra=True)):
            self.records[0]["attempts"][0] = dict(original, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.compare()

    def test_wrong_strategy_or_context_shape(self):
        for changed in (dict(strategy="human"), dict(strategy="optional"), dict(elapsed_ns=True),
                        dict(context=dict(self.context, goals=[{}])), dict(human_effort_ns=-4),
                        dict(context=dict(self.context, held_out=1)),
                        dict(context=dict(self.context, budget=dict(self.context["budget"], elapsed_ns=100.0)))):
            self.records[0] = dict(self.record("ai"), **changed)
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.compare()
        self.records.pop(0)
        with self.assertRaisesRegex(ValueError, "missing"):
            self.compare()


class H1Calibration(unittest.TestCase):
    def setUp(self):
        self.policy = native.model_policy(native.ROOT, native.ROOT / "lean")
        self.rows = {}

        def add(phase, wall_ns=1, **details):
            self.rows[phase] = dict(phase=phase, outcome="completed", details=details, wall_ns=wall_ns, cpu_ns=0)

        add("suite", 60)
        add("m0.cold", packet=digest(1), proof_bytes=10)
        for label, reasons in (("authored", ["checked"]), ("scripted", ["kernel", "axiom", "checked"])):
            attempts = []
            add("h1." + label, 20, policy=self.policy, attempts=attempts)
            for i, reason in enumerate(reasons, 1):
                packet = dict(packet=digest(i if label == "authored" else i + 1), proof_bytes=10)
                attempts.append(dict(number=i, parent=i - 1 or None, reason=reason, **packet))
                add(f"h5.{label}.export.{i}", 2, **packet)
                add(f"h5.{label}.check.{i}", 3, policy=self.policy, reason=reason, **packet)
            add("h1.offline" if label == "scripted" else "h5.authored.offline", 4,
                policy=self.policy, reason="checked", **packet)

    def report(self):
        record = dict(format=benchmark.FORMAT, environment={}, max_process_rss_kib=1,
                      measurements=list(self.rows.values()))
        benchmark.summarize([record])
        h1.validate({name: row["details"] for name, row in self.rows.items()})
        return h5_calibration.report(record)

    def test_calibration_keeps_joint_packet_and_negative_controls(self):
        result = self.report()
        self.assertFalse(result["context"]["held_out"])
        scripted = result["strategies"]["scripted"]
        self.assertEqual(scripted["failures_by_reason"], {"kernel": 1, "axiom": 1})
        self.assertEqual(scripted["checked_rate"], "1/1")
        self.assertEqual((scripted["elapsed_ns"], scripted["replay_ns"], scripted["proof_bytes"]), (24, 13, 30))
        self.assertEqual(scripted["repair"]["elapsed_ns"], 14)
        self.assertIsNone(result["strategies"]["authored"]["human_effort_ns"])
        self.assertFalse(any("h5" in name.lower() for name in native.CONSUMER_INPUTS))
        self.assertFalse(h5.can_claim_productivity(result))

    def test_wrong_checker_goal_packet_replay_or_lineage(self):
        original = self.rows
        for phase, change in (("h5.scripted.check.2", dict(reason="checked")),
                              ("h5.scripted.export.2", dict(proof_bytes=12)),
                              ("h5.authored.offline", dict(packet=digest(4))),
                              ("h1.offline", dict(reason="axiom")),
                              ("h5.scripted.check.1", dict(policy=digest(4))),
                              ("m0.cold", dict(proof_bytes=11))):
            self.rows = deepcopy(original)
            self.rows[phase]["details"].update(change)
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                self.report()
        self.rows = deepcopy(original)
        self.rows["h1.scripted"]["details"]["attempts"][2]["parent"] = 1
        with self.assertRaisesRegex(ValueError, "lineage"):
            self.report()
        self.rows = original
        for row in self.rows.values():
            if "policy" in row["details"]:
                row["details"]["policy"] = digest(999)
        with self.assertRaisesRegex(ValueError, "policy"):
            self.report()

    def test_missing_extra_overlapping_and_overdue_measurements(self):
        self.rows["h1.scripted"]["wall_ns"] = 14
        with self.assertRaisesRegex(ValueError, "bounds"):
            self.report()
        self.rows["h1.scripted"]["wall_ns"] = 20
        self.rows["h1.offline"]["wall_ns"] = h1.SECONDS * 10**9 + 1
        with self.assertRaisesRegex(ValueError, "bounds"):
            self.report()
        self.rows["h1.offline"]["wall_ns"] = 4
        self.rows["h5.extra"] = dict(self.rows["h1.offline"], phase="h5.extra")
        with self.assertRaisesRegex(ValueError, "extra"):
            self.report()
        del self.rows["h5.extra"], self.rows["h5.scripted.check.3"]
        with self.assertRaisesRegex(ValueError, "missing"):
            self.report()


if __name__ == "__main__":
    unittest.main()
