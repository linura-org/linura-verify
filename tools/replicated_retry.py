"""Independent delivery histories for a deterministic application over the retry log."""

from hashlib import sha256
from itertools import product

from tools import evidence, log_retry, native, replay, storage
from tools.benchmark import comparable, phase
from tools.repository import require

MODEL = ("PrefixLog", "LogRetry", "ReplicatedRetry", "ReplicatedRetryTests")
PHASES = ("replica.proof", "replica.histories", "replica.controls")


def action(cut, reboot=False):
    return dict(cut=cut, restarts=[0, 1, 0] if reboot else [], reboot=reboot)


def message(slot, body, cut=2, reboot=False):
    return dict(slot=slot, body=body, action=action(cut, reboot))


def peer(old, messages, retries):
    return dict(old=old, messages=messages, retries=retries)


def register(log):
    """Expand the affine commands backwards. Each offset is scaled by all later factors."""
    value, scale = 0, 1
    for body in reversed(log):
        if not body:
            break
        value += scale * sum(body[1:])
        scale *= body[0]
    return [log, [len(log), value]]


def reference(history, replica):
    old, retries = replica["old"], replica["retries"]
    log, records = old, []
    applicable = old == history[:len(old)]
    for m in replica["messages"]:
        slot, payload = m["slot"], m["body"]
        command = dict(old=log, slot=slot, payload=payload, cuts=[m["action"]["cut"]])
        (response, log), = log_retry.reference(command)
        applicable &= slot < len(history) and history[slot] == payload
        records.append([response, register(log)])
    # In the ordered repair pass all slots beyond the first missing publication
    # are gaps. Compute the contiguous published prefix without replaying retries.
    end = len(log)
    for i in range(len(log), len(history)):
        batch = retries[i] if i < len(retries) else []
        if not any(a["cut"] == 2 for a in batch):
            applicable = False
            break
        end += 1
    final = log + history[len(log):end]
    fixes, rebuilt = [], log
    for i in range(len(log), min(len(retries), len(history))):
        cuts = [a["cut"] for a in retries[i]]
        for response, rebuilt in log_retry.reference(dict(old=rebuilt, slot=i, payload=history[i], cuts=cuts)):
            fixes.append([response, register(rebuilt)])
    require(final == rebuilt, "repair trace skipped a missing publication")
    return [register(old), records, register(log), applicable, register(final), fixes]


def histories():
    for history in ([[1, 3], [2, 1], [1, 3]], [[2, 1], [], [3, 0, 2]]):
        complete = [[action(1, True), action(2, True), action(2)] for _ in history]
        for slots in product(range(3), repeat=3):
            for cuts in ((2, 2, 2), (0, 1, 2), (2, 1, 2)):
                sent = [message(i, history[i], c, j != 0) for j, (i, c) in enumerate(zip(slots, cuts, strict=True))]
                for prior in (0, 1):
                    yield dict(history=history, peers=[
                        peer([], sent, complete), peer(history[:prior], sent[::-1], complete)])
        for cuts in product(range(3), repeat=3):
            retries = [[action(c, True)] for c in cuts]
            yield dict(history=history, peers=[peer([], [], retries), peer(history[:1], [], retries)])
    yield dict(history=[], peers=[peer([], [], []), peer([], [], [])])
    yield from witnesses().values()


def witnesses():
    history = [[1, 2], [3, 1]]
    first, second = [message(i, body) for i, body in enumerate(history)]
    other = message(0, [1, 3])
    full = [[action(2)], [action(2, True)]]
    return {
        "fork": dict(history=history, peers=[peer([], [first], full), peer([], [other], full)]),
        "duplicate": dict(history=history, peers=[peer([], [first, first], full), peer([], [first], full)]),
        "gap": dict(history=history, peers=[peer([], [second], full), peer([], [second], [[], [action(2)]])]),
        "conflict": dict(history=history, peers=[peer(history, [other], []), peer(history, [first], [])]),
        "changed-prefix": dict(history=history, peers=[peer([[1, 3]], [], full), peer(history, [], [])]),
        "same-value": dict(history=history, peers=[peer([], [message(0, [2, 2])], full), peer([], [first], full)]),
    }


def observe(case):
    return [reference(case["history"], p) for p in case["peers"]]


def corpus():
    trials = list(histories())
    data = evidence.canonical(trials)
    expected = b"".join(evidence.canonical(observe(t)) for t in trials)
    require(max(len(data), len(expected)) <= native.MAX_PACKET, "oversized replica corpus")
    return data, expected, len(trials)


def controls():
    cases = witnesses()
    fork = observe(cases["fork"])
    require(fork[0][2][1] == [1, 2] and fork[1][2][1] == [1, 3] and not fork[1][3]
            and fork[0][4] != fork[1][4], "lost fork witness")
    dup = observe(cases["duplicate"])
    require(dup[0][1][-1] == [2, [[[1, 2]], [1, 2]]] and dup[0][4] == dup[1][4],
            "reapplied duplicate")
    gap = observe(cases["gap"])
    require(gap[0][1][0][0] == 4 and gap[0][4][1] == [2, 7] and gap[1][4] == [[], [0, 0]]
            and not gap[1][3], "repair skipped a missing slot")
    conflict = observe(cases["conflict"])
    require(conflict[0][1][0][0] == 3 and conflict[0][2] == conflict[1][2] and not conflict[0][3],
            "accepted a conflicting packet")
    damaged = observe(cases["changed-prefix"])
    require(not damaged[0][3] and damaged[0][4] != damaged[1][4], "accepted a changed prefix")
    same = observe(cases["same-value"])
    require(not same[0][3] and same[0][4][1] == same[1][4][1] and same[0][4][0] != same[1][4][0],
            "compared state without its history")


def sources():
    files = ("tools/log_retry.py", "tools/replicated_retry.py", *(f"lean/{m}.lean" for m in MODEL))
    result = {path: storage.read_regular(native.ROOT / path, native.MAX_PACKET, path) for path in files}
    require(all(0 < len(raw) <= native.MAX_PACKET for raw in result.values()), "invalid replica source size")
    return result


def measurement(inputs, data, expected, count):
    return dict(subject=replay.identity(inputs), cases=count, peers=2*count, controls=len(witnesses()),
                corpus=sha256(data).hexdigest(), expected=sha256(expected).hexdigest())


def validate(observed):
    scope = measurement(sources(), *corpus())
    require(all(comparable(observed.get(name)) == comparable(scope) for name in PHASES),
            "missing or changed replica comparison")


def exercise(work, stage, build, execute):
    data, expected, count = corpus()
    inputs = sources()
    scope = measurement(inputs, data, expected, count)
    with phase(PHASES[0], **scope):
        build("ReplicatedRetry")
        driver = stage("ReplicatedRetryTests")
    with phase(PHASES[1], **scope):
        path = work / "replicas.json"
        path.write_bytes(data)
        actual = execute(driver, cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == data, "replica comparison disagreement")
        require(inputs == sources() and all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"]
                                            for m in MODEL), "changed replica model")
    with phase(PHASES[2], **scope):
        controls()
    print(f"Replicated log matched {count} paired delivery and repair histories.", flush=True)
