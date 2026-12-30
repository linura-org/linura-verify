"""Simulate lost acknowledgements on a single-writer append log."""

from hashlib import sha256
from itertools import product

from tools import evidence, native, replay, trust
from tools.benchmark import comparable, phase
from tools.repository import require

MODEL = ("PrefixLog", "LogRetry", "LogRetryTests")
PHASES = ("retry.attempts", "retry.controls")


def schedules():
    for old in ([], [[]], [[7], [], [7]]):
        for slot in range(len(old)+2):
            for payload in ([], [7], [7, 0]):
                for cuts in product(range(3), repeat=3):
                    yield dict(old=old, slot=slot, payload=payload, cuts=list(cuts))


def reference(case, *, blind=False):
    """The oracle uses a map of published positions. It never simulates trimming."""
    entries = dict(enumerate(case["old"]))
    name, payload = case["slot"], case["payload"]
    require(type(name) is int and name >= 0, "invalid log slot")
    result = []
    for c in case["cuts"]:
        require(type(c) is int and c in (0, 1, 2), "invalid durability cut")
        if name in entries and not blind:
            reply = 2 if payload == entries[name] else 3
        elif name > len(entries):
            reply = 4
        elif c == 2:
            reply = 0
            entries[len(entries)] = payload
        else:
            reply = 1
        result.append([reply, list(entries.values())])
    return result


def corpus():
    rows = list(schedules())
    data = evidence.canonical(rows)
    expected = b"".join(evidence.canonical(reference(r)) for r in rows)
    require(len(rows) == 810 and max(len(data), len(expected)) <= native.MAX_PACKET, "wrong retry corpus")
    return data, expected


def validate(observed):
    data, expected = corpus()
    scope = observed.get(PHASES[0])
    require(type(scope) is dict and trust.identity(scope.get("subject"))
            and comparable(scope) == comparable(dict(subject=scope["subject"], cases=810,
                                                      inputs=sha256(data).hexdigest(),
                                                      expected=sha256(expected).hexdigest()))
            and comparable(observed.get(PHASES[1])) == comparable(scope), "incomplete retry measurements")


def exercise(work, stage, build, execute):
    data, expected = corpus()
    inputs = {f"lean/{name}.lean": (native.ROOT / "lean" / (name+".lean")).read_bytes() for name in MODEL}
    inputs["tools/log_retry.py"] = (native.ROOT / "tools/log_retry.py").read_bytes()
    scope = dict(subject=replay.identity(inputs), cases=810, inputs=sha256(data).hexdigest(),
                 expected=sha256(expected).hexdigest())
    with phase(PHASES[0], **scope):
        build("LogRetry")
        script = stage("LogRetryTests")
        path = work / "retries.json"
        path.write_bytes(data)
        actual = execute(script, cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == data, "lost-reply disagreement")
        require(all((native.ROOT / k).read_bytes() == raw for k, raw in inputs.items())
                and all((work / (m+".lean")).read_bytes() == inputs[f"lean/{m}.lean"] for m in MODEL),
                "retry sources changed")
    with phase(PHASES[1], **scope):
        case = dict(old=[[7]], slot=1, payload=[4], cuts=[2, 2])
        good, bad = reference(case), reference(case, blind=True)
        require(good[-1] == [2, [[7], [4]]] and bad[-1] == [0, [[7], [4], [4]]],
                "lost duplicate witness")
        require(reference(dict(case, slot=0)) == [[3, [[7]]]]*2, "stale write accepted")
    print("Lost replies matched 810 three-attempt schedules.", flush=True)
