"""Experimental single-writer append and recovery traces. No evidence-store I/O."""

from hashlib import sha256

from tools import evidence, native, replay, trust
from tools.benchmark import comparable, phase
from tools.repository import require

MODEL = ("PrefixLog", "PrefixLogTests")
PHASES = ("log.proof", "log.cuts", "log.controls")


def trials():
    for old in ([], [0], [255, 0, 255]):
        for batch in ([], [0], [1, 2, 1], list(range(8))):
            for count in range(len(batch) + 2):
                published = count > len(batch)
                schedules = [[]]
                for first in range(len(batch) + 2):
                    schedules.extend(([first], [first, 1], [1, 0, first, 2, 0]))
                for steps in schedules:
                    yield dict(old=old, batch=batch, staged=min(count, len(batch)),
                               published=published, steps=steps)


def trace(t):
    old, batch = t["old"], t["batch"]
    size = t["staged"]
    require(type(size) is int and 0 <= size <= len(batch) and type(t["published"]) is bool
            and (not t["published"] or size == len(batch)), "publication before durable data")
    durable = old + batch[:size]
    prefix = old + batch if t["published"] else old
    # Roll back one record at a time, independently of Lean's bulk truncation.
    remaining = durable.copy()
    for fuel in t["steps"]:
        require(type(fuel) is int and fuel >= 0, "invalid recovery budget")
        for _ in range(min(fuel, len(remaining) - len(prefix))):
            remaining.pop()
    return [durable, prefix, remaining, prefix, prefix, prefix]


def check(expected, raw):
    require(raw == expected, "interrupted log recovery disagreement")


def inputs():
    rows = list(trials())
    cases = evidence.canonical(rows)
    answers = b"".join(evidence.canonical(trace(t)) for t in rows)
    require(max(len(cases), len(answers)) <= native.MAX_PACKET, "log trials too large")
    return cases, answers, len(rows)


def controls():
    t = dict(old=[9], batch=[4, 5, 6], staged=3, published=False, steps=[1, 1])
    right = trace(t)
    require(right == [[9, 4, 5, 6], [9], [9, 4], [9], [9], [9]], "lost repeated recovery witness")
    for slot, value in ((3, [9, 4]), (4, []), (5, [9, 4, 5, 6])):
        wrong = right.copy()
        wrong[slot] = value
        try:
            check(evidence.canonical(right), evidence.canonical(wrong))
        except ValueError:
            continue
        raise ValueError("missed broken recovery")


def validate(observed):
    cases, answers, count = inputs()
    scope = observed.get(PHASES[0])
    require(type(scope) is dict and trust.identity(scope.get("subject")), "missing log model")
    expected = dict(subject=scope["subject"], trials=count, corpus=sha256(cases).hexdigest(),
                    expected=sha256(answers).hexdigest())
    require(all(comparable(observed.get(name)) == comparable(expected) for name in PHASES),
            "different log recovery inputs")


def measurement(root, cases, answers, count):
    sources = {f"lean/{m}.lean": (root / f"lean/{m}.lean").read_bytes() for m in MODEL}
    sources["tools/prefix_log.py"] = (native.ROOT / "tools/prefix_log.py").read_bytes()
    scope = dict(subject=replay.identity(sources), trials=count, corpus=sha256(cases).hexdigest(),
                 expected=sha256(answers).hexdigest())
    return scope, sources


def exercise(compiler, root, work, run):
    work.mkdir()
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    cases, answers, count = inputs()
    scope, sources = measurement(root, cases, answers, count)
    with phase(PHASES[0], **scope):
        build(MODEL[0])
        module = stage(MODEL[1])
    with phase(PHASES[1], **scope):
        path = work / "cuts.json"
        path.write_bytes(cases)
        check(answers, execute(module, cwd=work, limit=len(answers)))
        require(path.read_bytes() == cases and all((native.ROOT / k).read_bytes() == v
                                                  for k, v in sources.items()), "changed log inputs")
    with phase(PHASES[2], **scope):
        controls()
    from tools import log_adequacy
    log_adequacy.exercise(scope, work, stage, execute, run)
    from tools import log_retry
    log_retry.exercise(work, stage, build, execute)
    from tools import replicated_retry
    replicated_retry.exercise(work, stage, build, execute)
    from tools import distributed_protocol
    distributed_protocol.exercise(work, stage, execute)
    print(f"Log recovery matched {count} crash schedules.", flush=True)
