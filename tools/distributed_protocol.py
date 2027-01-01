"""Bounded E8 protocol diagnostics for ordered replicated commands."""

from hashlib import sha256
from itertools import permutations
import json

try:
    from tools.repository import require
except ModuleNotFoundError:  # Keep the bounded adapter runnable in a minimal checkout.
    def require(condition, message):
        if not condition:
            raise ValueError(message)

FORMAT = "linura-verify.distributed-protocol/v1"
MAX_CASES = 4096


def command(slot, payload, epoch=1):
    require(type(slot) is int and slot >= 0, "invalid command slot")
    require(type(epoch) is int and epoch > 0, "invalid command epoch")
    require(type(payload) is list and all(type(x) is int and 0 <= x <= 255 for x in payload),
            "invalid command payload")
    return {"slot": slot, "payload": payload[:], "epoch": epoch}


def deliver(log, item):
    """Apply one command to a committed prefix without mutating either input."""
    require(type(log) is list and all(type(row) is dict for row in log), "invalid committed log")
    item = command(item["slot"], item["payload"], item["epoch"])
    slot = item["slot"]
    if slot < len(log):
        prior = log[slot]
        if prior["payload"] != item["payload"]:
            return "conflict", log[:]
        if prior["epoch"] != item["epoch"]:
            return "epoch-conflict", log[:]
        return "duplicate", log[:]
    if slot > len(log):
        return "gap", log[:]
    return "stored", log[:] + [item]


def replay(deliveries):
    """Return the ordered status trace and committed prefix for one replica."""
    log, statuses = [], []
    for item in deliveries:
        status, log = deliver(log, item)
        statuses.append(status)
    return {"statuses": statuses, "log": log}


def compatible(log, history):
    return len(log) <= len(history) and all(row == history[i] for i, row in enumerate(log))


def repair(history, replicas):
    """Allow catch-up only when every local prefix matches one writer history."""
    require(type(history) is list and type(replicas) is list and replicas, "missing protocol history")
    history = [command(row["slot"], row["payload"], row["epoch"]) for row in history]
    require([row["slot"] for row in history] == list(range(len(history))), "non-contiguous history")
    observations = [replay(deliveries) for deliveries in replicas]
    safe = all(compatible(row["log"], history) for row in observations)
    return {"safe": safe, "observations": observations, "target": history[:] if safe else []}


def cases():
    """Generate a bounded campaign with independent adversarial controls."""
    history = [command(0, [1, 2]), command(1, []), command(2, [3, 4], 2)]
    first_two = history[:2]
    rows = []
    for order in permutations(first_two):
        for duplicate in (False, True):
            deliveries = list(order) + ([order[-1]] if duplicate else [])
            rows.append({"name": "ordered", "history": first_two, "replicas": [deliveries, list(order)]})
    rows.extend([
        {"name": "gap", "history": history, "replicas": [[history[1], history[0]], []]},
        {"name": "fork", "history": first_two, "replicas": [[history[0]], [command(0, [9, 9])]]},
        {"name": "epoch", "history": first_two, "replicas": [[history[0]], [command(0, history[0]["payload"], 2)]]},
        {"name": "partition", "history": history, "replicas": [[history[0]], []]},
        {"name": "catch-up", "history": history, "replicas": [[history[0]], list(history)]},
    ])
    require(0 < len(rows) <= MAX_CASES, "invalid protocol campaign")
    return rows


def observe(case):
    return repair(case["history"], case["replicas"])


def campaign():
    rows = cases()
    results = [observe(row) for row in rows]
    require(any(not row["safe"] for row in results), "missing negative protocol controls")
    require(any(row["safe"] for row in results), "missing positive protocol control")
    return rows, results


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def report():
    rows, results = campaign()
    return {"format": FORMAT, "cases": len(rows), "safe": sum(row["safe"] for row in results),
            "rejected": sum(not row["safe"] for row in results), "corpus": digest(rows),
            "observations": digest(results), "diagnostic_only": True}


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True))

