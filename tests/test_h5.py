"""Adversarial tests for matched H5 evaluation records."""

import unittest

from tools.h5 import FORMAT, can_claim_productivity, compare, validate


def digest(number):
    return f"{number:064x}"


class H5Tests(unittest.TestCase):
    def setUp(self):
        self.goals = [digest(1), digest(2)]
        self.budget = {"elapsed_ms": 1000, "inference_tokens": 500, "proof_bytes": 10000}
        self.context = {
            "goals": self.goals, "checker": digest(9), "contract": digest(10),
            "seed": "held-out-v1", "held_out": True,
        }

    def record(self, strategy, *, second_status="checked"):
        return {
            "format": FORMAT, "strategy": strategy, "context": self.context,
            "attempts": [
                {"goal": self.goals[0], "status": "checked", "elapsed_ms": 3,
                 "inference_tokens": 0, "proof_bytes": 10, "reason": "checked"},
                {"goal": self.goals[1], "status": second_status, "elapsed_ms": 5,
                 "inference_tokens": 2, "proof_bytes": 11,
                 "reason": "checked" if second_status == "checked" else "timeout"},
            ],
        }

    def test_matched_strategies_produce_diagnostic_metrics(self):
        result = compare([self.record("human"), self.record("automated"),
                          self.record("ai")], goals=self.goals, budget=self.budget)
        self.assertEqual(result["strategies"]["human"]["checked_rate"], "2/2")
        self.assertTrue(result["strategies"]["ai"]["complete"])
        self.assertFalse(can_claim_productivity(result))

    def test_incomplete_run_is_retained_and_not_a_claim(self):
        result = compare([self.record("human", second_status="timeout"),
                          self.record("automated")], goals=self.goals, budget=self.budget)
        self.assertFalse(result["strategies"]["human"]["complete"])
        self.assertEqual(result["strategies"]["human"]["failed"], 1)

    def test_goal_or_contract_drift_is_rejected(self):
        changed = self.record("human")
        changed["context"] = dict(self.context, contract=digest(11))
        with self.assertRaisesRegex(ValueError, "contexts differ|evaluation goal"):
            compare([self.record("automated"), changed], goals=self.goals, budget=self.budget)

    def test_missing_and_duplicate_goals_are_rejected(self):
        changed = self.record("human")
        changed["attempts"] = changed["attempts"][:1]
        with self.assertRaisesRegex(ValueError, "missing"):
            validate(changed, goals=self.goals, budget=self.budget)
        changed = self.record("human")
        changed["attempts"][1]["goal"] = self.goals[0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate(changed, goals=self.goals, budget=self.budget)

    def test_attempt_budget_and_status_pair_are_rejected(self):
        changed = self.record("human")
        changed["attempts"][0]["elapsed_ms"] = 1001
        with self.assertRaisesRegex(ValueError, "exceeds"):
            validate(changed, goals=self.goals, budget=self.budget)
        changed = self.record("human")
        changed["attempts"][0]["status"] = "checked"
        changed["attempts"][0]["reason"] = "timeout"
        with self.assertRaisesRegex(ValueError, "disagree"):
            validate(changed, goals=self.goals, budget=self.budget)

    def test_unheld_out_or_unknown_strategy_is_rejected(self):
        changed = self.record("human")
        changed["context"]["held_out"] = False
        with self.assertRaisesRegex(ValueError, "held-out"):
            validate(changed, goals=self.goals, budget=self.budget)
        changed = self.record("research")
        with self.assertRaisesRegex(ValueError, "unknown"):
            validate(changed, goals=self.goals, budget=self.budget)

    def test_duplicate_strategy_and_context_seed_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compare([self.record("human"), self.record("human")],
                    goals=self.goals, budget=self.budget)
        changed = self.record("automated")
        changed["context"] = dict(self.context, seed="other")
        with self.assertRaisesRegex(ValueError, "contexts differ"):
            compare([self.record("human"), changed], goals=self.goals, budget=self.budget)

    def test_empty_attempts_and_claim_boundary(self):
        changed = self.record("human")
        changed["attempts"] = []
        with self.assertRaisesRegex(ValueError, "attempt count"):
            validate(changed, goals=self.goals, budget=self.budget)
        self.assertFalse(can_claim_productivity({
            "format": FORMAT, "diagnostic_only": True,
        }))


if __name__ == "__main__":
    unittest.main()
