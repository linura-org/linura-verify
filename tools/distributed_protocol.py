"""E8. Withhold the entire repair unless every committed log can catch up."""

from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import evidence, log_retry, native, replay as receipts, replicated_retry as replicas  # noqa: E402
from tools.benchmark import phase  # noqa: E402
from tools.repository import require  # noqa: E402

FORMAT = "linura-verify.distributed-protocol/v1"
PHASE = "replica.publication"
MAX_CASES = 4096
MAX_SLOTS = 64
MAX_PEERS = 16
MAX_BYTES = 64


def command(slot, payload, epoch=1):
    require(type(slot) is int and 0 <= slot < MAX_SLOTS, "invalid command slot")
    require(type(epoch) is int and 0 < epoch <= 255, "invalid command epoch")
    require(type(payload) is list and len(payload) <= MAX_BYTES
            and all(type(x) is int and 0 <= x <= 255 for x in payload), "invalid command payload")
    return {"slot": slot, "payload": payload[:], "epoch": epoch}


def validate_command(item):
    require(type(item) is dict and set(item) == {"slot", "payload", "epoch"}, "invalid command")
    return command(**item)


def checked_log(log):
    require(type(log) is list and len(log) <= MAX_SLOTS, "invalid committed log")
    rows = [validate_command(row) for row in log]
    require(all(i == row["slot"] for i, row in enumerate(rows)), "non-contiguous history")
    return rows


def tagged(row):
    return [row["epoch"], *row["payload"]]


def deliver(log, item):
    """E6 determines the slot decision. Epoch is part of payload identity."""
    log, item = checked_log(log), validate_command(item)
    slot = item["slot"]
    request = dict(old=list(map(tagged, log)), slot=slot, payload=tagged(item), cuts=[2])
    (code, _), = log_retry.reference(request)
    if code == 0:
        return "stored", log + [item]
    if code == 3 and log[slot]["payload"] == item["payload"]:
        return "epoch-conflict", log
    return {2: "duplicate", 3: "conflict", 4: "gap"}[code], log


def replay(deliveries):
    require(type(deliveries) is list and len(deliveries) <= 2 * MAX_SLOTS, "invalid delivery batch")
    log, statuses = [], []
    for item in deliveries:
        status, log = deliver(log, item)
        statuses.append(status)
    return {"statuses": statuses, "log": log}


def publish(history, logs, readiness):
    """Consume E7 committed prefixes and per-slot publication observations."""
    history = checked_log(history)
    require(type(logs) is list and 0 < len(logs) <= MAX_PEERS
            and type(readiness) is list and len(readiness) == len(logs), "invalid membership")
    peers = []
    for log, ready in zip(logs, readiness, strict=True):
        prior = checked_log(log)
        require(type(ready) is list and len(ready) == len(history)
                and all(type(x) is bool for x in ready), "invalid per-slot observations")
        peers.append(dict(prior=list(map(tagged, prior)), ready=ready[:]))
    writer = list(map(tagged, history))
    def wire(items):
        return [[item[0], item[1:]] for item in items]

    batch = dict(history=wire(writer), peers=[dict(p, prior=wire(p["prior"])) for p in peers])
    # No partial publication. Failed delivery attempts outside the committed
    # prefix have no bearing on the identity of the state to be repaired.
    if not all(p["prior"] == writer[:len(p["prior"])] and all(p["ready"][len(p["prior"]):]) for p in peers):
        return batch, None
    result = []
    for p in peers:
        retries = [[replicas.action(2 if ok else 1, True)] for ok in p["ready"]]
        trace = replicas.reference(writer, replicas.peer(p["prior"], [], retries))
        require(trace[3] and trace[4][0] == writer, "ordered replica catch-up changed")
        result.append([trace[4][0], len(trace[4][0])])
    return batch, result


def repair(history, replicas):
    history = checked_log(history)
    require(type(replicas) is list and 0 < len(replicas) <= MAX_PEERS, "invalid membership")
    observations = [replay(deliveries) for deliveries in replicas]
    _, result = publish(history, [v["log"] for v in observations], [[True] * len(history)] * len(replicas))
    safe = result is not None
    return {"safe": safe, "observations": observations, "target": history if safe else []}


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


def trials():
    for case in cases():
        history = case["history"]
        logs = [replay(messages)["log"] for messages in case["replicas"]]
        yield publish(history, logs, [[True] * len(history)] * len(logs))
    # Reuse every E7 delivery observation before its local repair. A retry
    # slot is available exactly when at least one attempt published it.
    def wrap(log):
        return [command(i, body) for i, body in enumerate(log)]

    for t in replicas.histories():
        logs = [wrap(observed[2][0]) for observed in replicas.observe(t)]
        ready = [[any(a["cut"] == 2 for a in batch) for batch in peer["retries"]] for peer in t["peers"]]
        for slots in ready:
            slots.extend([False] * (len(t["history"]) - len(slots)))
        yield publish(wrap(t["history"]), logs, ready)


    history = [command(0, []), command(1, [1], 2)]
    members = [history, [], history[:1]]
    for available in (True, False):
        yield publish(history, members, [[False, False], [True, True], [False, available]])
    for changed in (command(1, [1], 3), command(1, [9], 2)):
        yield publish(history, [history, [], [history[0], changed]], [[True, True]] * 3)


def prepare():
    rows, results = zip(*trials())
    packet, expected = map(evidence.canonical, (rows, results))
    require(len(rows) == 398 and max(len(packet), len(expected)) <= native.MAX_PACKET, "incomplete protocol corpus")
    inputs = replicas.sources()
    linked = receipts.identity(inputs)
    for path in ("lean/DistributedProtocol.lean", "tools/distributed_protocol.py", "tools/prefix_log.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    inputs.update(packet=packet, expected=expected, diagnostic=evidence.canonical(report()))
    counts = dict(cases=len(rows), published=sum(v is not None for v in results),
                  withheld=sum(v is None for v in results))
    require((counts["published"], counts["withheld"]) == (337, 61), "changed publication decisions")
    return packet, expected, dict(subject=receipts.identity(inputs), replica=linked, **counts)


def exercise(work, stage, execute):
    packet, expected, scope = prepare()
    with phase(PHASE, **scope):
        path = work / "distributed.json"
        path.write_bytes(packet)
        module = stage("DistributedProtocol")
        require(execute(module, cwd=work, limit=len(expected)) == expected, "distributed publication disagreement")
        require(path.read_bytes() == packet and prepare() == (packet, expected, scope)
                and all((work / name).read_bytes() == (native.ROOT / "lean" / name).read_bytes()
                        for name in (module, "ReplicatedRetry.lean", "LogRetry.lean", "PrefixLog.lean")),
                "changed distributed inputs")
    print(f"Distributed repair checked {scope['cases']} publication decisions.", flush=True)


def validate(observed):
    _, _, scope = prepare()
    require(evidence.canonical(observed.get(PHASE)) == evidence.canonical(scope)
            and all(type(observed.get(k)) is dict and observed[k].get("subject") == scope["replica"]
                    for k in replicas.PHASES), "missing or detached distributed publication")


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True))
