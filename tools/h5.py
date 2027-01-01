"""Diagnostic accounting for serial and controlled parallel searches. No parser, worker or admission path."""

from collections import Counter
from fractions import Fraction
from statistics import median

from tools.repository import require
from tools.trust import identity

FORMAT = "linura-verify.h5/v1"
STRATEGIES = {"human", "automated", "ai"}
OUTCOMES = {"checked": "checked", "kernel": "failed", "axiom": "failed",
            "counterexample": "failed", "invalid": "failed", "timeout": "timeout",
            "unsupported": "unsupported", "error": "error"}
MAX_ATTEMPTS = 256
COSTS = ("elapsed_ns", "inference_tokens", "inference_microusd", "proof_bytes")


def _count(value):
    return type(value) is int and 0 <= value < 2**63


def _context(context, *, calibration, worker_study=False):
    require(type(context) is dict and set(context) == {
        "goals", "checker", "contract", "seed", "held_out", "budget", "strategies"
    }, "invalid evaluation context")
    goals = context["goals"]
    require(type(goals) is list and 0 < len(goals) <= MAX_ATTEMPTS
            and all(map(identity, goals)) and goals == sorted(set(goals)),
            "goals must be valid, sorted and unique")
    require(identity(context["checker"]) and identity(context["contract"]),
            "invalid checker or contract")
    seed = context["seed"]
    require(type(seed) is str and 0 < len(seed) <= 128 and seed.isascii() and seed.isprintable(),
            "invalid evaluation seed")
    require(context["held_out"] is (not calibration), "wrong held-out scope")
    choices = {"authored", "scripted"} if calibration else STRATEGIES
    strategies = context["strategies"]
    require(type(strategies) is list and (len(strategies) == 1 if worker_study else 2 <= len(strategies) <= len(choices))
            and all(type(s) is str and s in choices for s in strategies)
            and strategies == sorted(set(strategies)), "invalid strategy selection")
    budget = context["budget"]
    require(type(budget) is dict and set(budget) == set(COSTS)
            and all(map(_count, budget.values())) and budget["elapsed_ns"] > 0,
            "invalid evaluation budget")


def _summarize(record, expected, replays, *, schedule=None):
    require(type(record) is dict and set(record) == {
        "format", "strategy", "context", "attempts", "elapsed_ns", "human_effort_ns"
    } and record["format"] == FORMAT, "invalid evaluation record")
    require(record["strategy"] in expected["strategies"], "unknown evaluation strategy")
    # Validate the copy too. Python equality equates true with 1 and 1.0.
    _context(record["context"], calibration=not expected["held_out"], worker_study=schedule is not None)
    require(record["context"] == expected, "evaluation contexts differ")
    attempts = record["attempts"]
    require(type(attempts) is list and 0 < len(attempts) <= MAX_ATTEMPTS,
            "invalid attempt count")
    require(_count(record["elapsed_ns"]) and (record["human_effort_ns"] is None
            or _count(record["human_effort_ns"])), "invalid run effort")
    last = {}
    durations = Counter()
    failures = Counter()
    for row in attempts:
        require(type(row) is dict and set(row) == {
            "goal", "number", "status", "reason", "packet", "replay_ns", *COSTS
        }, "invalid attempt shape")
        goal, number = row["goal"], row["number"]
        require(identity(goal) and goal in expected["goals"], "attempt goal mismatch")
        previous = last.get(goal)
        require(_count(number) and number == (previous["number"] + 1 if previous else 1)
                and (not previous or previous["reason"] in ("kernel", "axiom", "invalid")),
                "duplicate, missing or forbidden retry")
        require(all(_count(row[k]) for k in (*COSTS, "replay_ns"))
                and row["replay_ns"] <= row["elapsed_ns"], "invalid attempt cost")
        reason = row["reason"]
        require(type(reason) is str and reason in OUTCOMES and OUTCOMES[reason] == row["status"],
                "attempt status and reason disagree")
        if row["status"] in ("checked", "failed"):
            require(identity(row["packet"]) and row["proof_bytes"] > 0 and row["replay_ns"] > 0,
                    "missing replay or proof")
            # A completed decision must match the consumer observation even across strategies.
            key = (expected["checker"], expected["contract"], goal, row["packet"])
            observation = replays.get(key)
            require(type(observation) is tuple and len(observation) == 2 and _count(observation[1])
                    and observation == (reason, row["proof_bytes"]), "replay disagreement")
        else:
            require(row["packet"] is None or identity(row["packet"]), "bad incomplete packet")
        if reason != "checked":
            failures[reason] += 1
        last[goal] = row
        durations[goal] += row["elapsed_ns"]
    require(set(last) == set(expected["goals"]), "missing frozen goal attempt")
    totals = {k: sum(row[k] for row in attempts) for k in (*COSTS, "replay_ns")}
    if schedule is None:
        require(sum(durations.values()) <= record["elapsed_ns"], "omitted serial work")
        accounting = {}
        overhead = record["elapsed_ns"] - totals["elapsed_ns"]
    else:
        accounting = _intervals(attempts, record["elapsed_ns"], *schedule)
        require(totals["elapsed_ns"] <= expected["budget"]["elapsed_ns"], "excess aggregate worker time")
        overhead = record["elapsed_ns"] - accounting["active_ns"]
    totals["elapsed_ns"] = record["elapsed_ns"]
    require(all(totals[k] <= expected["budget"][k] for k in COSTS), "run exceeds total budget")
    checked = [row for row in last.values() if row["status"] == "checked"]
    count = len(checked)
    retries = [row for row in attempts if row["number"] > 1]
    return dict(goals=len(last), checked=count, failed=len(last) - count, complete=count == len(last),
                checked_rate=f"{count}/{len(last)}", attempts=len(attempts), retries=len(retries),
                failures_by_reason=dict(failures),
                unresolved_by_reason=dict(Counter(r["reason"] for r in last.values()
                                                  if r["status"] != "checked")),
                median_goal_ns=str(median(map(Fraction, durations.values()))),
                overhead_ns=overhead, human_effort_ns=record["human_effort_ns"],
                checked_proof_bytes=sum(r["proof_bytes"] for r in checked),
                repair={k: sum(r[k] for r in retries) for k in totals},
                per_checked={k: f"{v}/{count}" if count else None for k, v in totals.items()},
                **totals, **accounting)


def _intervals(attempts, wall, slots, starts):
    """The worker union determines idle wall time. Every attempt is still charged."""
    require(type(starts) is list and len(starts) == len(attempts), "incomplete worker intervals")
    workers, goals, events = [0] * slots, {}, Counter()
    for attempt, start in zip(attempts, starts, strict=True):
        require(type(start) is dict and set(start) == {"worker", "offset_ns"}, "invalid worker interval")
        worker, offset = start["worker"], start["offset_ns"]
        goal = attempt["goal"]
        require(_count(worker) and worker < slots and _count(offset)
                and max(workers[worker], goals.get(goal, 0)) <= offset,
                "worker overlap or retry before previous attempt")
        end = offset + attempt["elapsed_ns"]
        require(offset < end <= wall, "attempt outside observed run")
        workers[worker] = goals[goal] = end
        events[offset] += 1
        events[end] -= 1
    previous = active = busy = simultaneous = total = 0
    for moment, change in sorted(events.items()):
        span = moment - previous
        busy += span if active else 0
        simultaneous += span if active > 1 else 0
        total += active * span
        previous = moment
        active += change
    require(active == 0 and total == sum(r["elapsed_ns"] for r in attempts), "worker accounting drift")
    return dict(slots=slots, active_ns=busy, simultaneous_ns=simultaneous, worker_ns=total)


def compare_workers(serial, parallel, *, expected, replays, calibration=False):
    """One frozen strategy and checker at two widths. Preserve the existing serial study contract."""
    require(type(calibration) is bool and type(replays) is dict, "missing worker study observations")
    _context(expected, calibration=calibration, worker_study=True)
    results = []
    for slots, sample in enumerate((serial, parallel), start=1):
        require(type(sample) is dict and set(sample) == {"record", "starts"}, "incomplete worker study")
        results.append(_summarize(sample["record"], expected, replays, schedule=(slots, sample["starts"])))
    return dict(format="linura-verify.h5-workers/v1", diagnostic_only=True, context=expected,
                overlap_observed=results[1]["simultaneous_ns"] > 0, serial=results[0], parallel=results[1])


def _compare(records, expected, replays, *, calibration):
    _context(expected, calibration=calibration)
    require(type(records) is list and len(records) == len(expected["strategies"]),
            "missing or extra evaluation strategies")
    require(type(replays) is dict, "missing consumer observations")
    result = {}
    for record in records:
        summary = _summarize(record, expected, replays)
        name = record["strategy"]
        require(name not in result, "duplicate evaluation strategy")
        result[name] = summary
    return dict(format=FORMAT, diagnostic_only=True, context=expected, strategies=result)


def compare(records, *, expected, replays):
    """Use a separately frozen study plan and consumer replay observations."""
    return _compare(records, expected, replays, calibration=False)


def calibrate(records, *, expected, replays):
    """Measure only the existing authored and scripted controls on known goals."""
    return _compare(records, expected, replays, calibration=True)


def can_claim_productivity(result):
    require(type(result) is dict and result.get("diagnostic_only") is True,
            "untrusted H5 result")
    return False
