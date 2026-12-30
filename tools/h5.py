"""H5 bounded evaluation records for matched proof-search experiments.

The evaluator compares diagnostics on identical frozen goals. It never turns
an attempt count, timing or inference count into a qualification claim.
"""

import statistics

FORMAT = "linura-verify.h5/v1"
STRATEGIES = {"human", "automated", "ai"}
STATUSES = {"checked", "failed", "timeout", "unsupported", "error"}
REASONS = {"checked", "counterexample", "invalid", "timeout", "unsupported", "error"}
MAX_ATTEMPTS = 256


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(value, label):
    _require(type(value) is str and len(value) == 64
             and all(char in "0123456789abcdef" for char in value), f"invalid {label}")
    return value


def _goal_set(goals):
    _require(type(goals) is list and goals and goals == sorted(set(goals)),
             "goals must be sorted and unique")
    return tuple(_digest(goal, "goal") for goal in goals)


def _attempts(record, goals, budget):
    attempts = record["attempts"]
    _require(type(attempts) is list and 0 < len(attempts) <= MAX_ATTEMPTS,
             "invalid attempt count")
    seen = set()
    for item in attempts:
        _require(type(item) is dict and set(item) == {
            "goal", "status", "elapsed_ms", "inference_tokens", "proof_bytes", "reason"
        }, "invalid attempt shape")
        goal = _digest(item["goal"], "attempt goal")
        _require(goal in goals and goal not in seen, "attempt goal mismatch or duplicate")
        seen.add(goal)
        _require(item["status"] in STATUSES and item["reason"] in REASONS,
                 "unknown attempt outcome")
        for field in ("elapsed_ms", "inference_tokens", "proof_bytes"):
            _require(type(item[field]) is int and item[field] >= 0, "invalid attempt budget")
            _require(item[field] <= budget[field], "attempt exceeds budget")
        _require((item["status"] == "checked") == (item["reason"] == "checked"),
                 "checked status and reason disagree")
    _require(seen == set(goals), "missing frozen goal attempt")


def validate(record, *, goals, budget):
    expected_goals = _goal_set(goals)
    _require(type(budget) is dict and set(budget) == {
        "elapsed_ms", "inference_tokens", "proof_bytes"
    }, "invalid evaluation budget")
    for value in budget.values():
        _require(type(value) is int and value > 0, "invalid evaluation budget")
    _require(type(record) is dict and set(record) == {
        "format", "strategy", "context", "attempts"
    }, "invalid evaluation record")
    _require(record["format"] == FORMAT and record["strategy"] in STRATEGIES,
             "unknown evaluation strategy")
    context = record["context"]
    _require(type(context) is dict and set(context) == {
        "goals", "checker", "contract", "seed", "held_out"
    }, "invalid evaluation context")
    _require(list(_goal_set(context["goals"])) == list(expected_goals),
             "evaluation goal set changed")
    for field in ("checker", "contract"):
        _digest(context[field], field)
    _require(type(context["seed"]) is str and 0 < len(context["seed"]) <= 128,
             "invalid evaluation seed")
    _require(type(context["held_out"]) is bool and context["held_out"],
             "evaluation must use held-out goals")
    _attempts(record, expected_goals, budget)
    return record


def compare(records, *, goals, budget):
    _require(type(records) is list and records, "no evaluation records")
    checked = {}
    baseline = None
    for record in records:
        validate(record, goals=goals, budget=budget)
        context = record["context"]
        identity = (tuple(context["goals"]), context["checker"], context["contract"],
                    context["seed"], context["held_out"])
        if baseline is None:
            baseline = identity
        _require(identity == baseline, "evaluation contexts differ")
        rows = record["attempts"]
        checked[record["strategy"]] = sum(item["status"] == "checked" for item in rows)
    _require(len(checked) == len(records), "duplicate evaluation strategy")
    total = len(goals)
    result = {}
    for strategy, count in checked.items():
        record = next(item for item in records if item["strategy"] == strategy)
        elapsed = [item["elapsed_ms"] for item in record["attempts"]]
        tokens = [item["inference_tokens"] for item in record["attempts"]]
        result[strategy] = {
            "goals": total,
            "checked": count,
            "failed": total - count,
            "checked_rate": f"{count}/{total}",
            "median_elapsed_ms": int(statistics.median(elapsed)),
            "inference_tokens": sum(tokens),
            "complete": count == total,
        }
    return {"format": FORMAT, "diagnostic_only": True, "context": baseline,
            "strategies": result}


def can_claim_productivity(result):
    _require(type(result) is dict and result.get("diagnostic_only") is True,
             "untrusted H5 result")
    return False
