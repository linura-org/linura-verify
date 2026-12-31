"""A bounded comparison for the C2 conditional service theorem."""

from collections import Counter, deque
from hashlib import sha256
from itertools import product
import json

from tools import evidence, native, replay, trust
from tools.benchmark import phase
from tools.repository import require, unique_object

MODEL = ("FifoHistory", "FifoProgress", "FifoProgressTests")
COUNTS = dict(gap=4442, covered=327, invalid=3, short=3, full=1)


def offer(value):
    return {"offer": {"item": value}}


def case(capacity, ahead, item, gap, ticks):
    return dict(capacity=capacity, ahead=ahead, item=item, gap=gap, ticks=list(ticks))


def exhaustive():
    """Equal initial payloads force the comparison to track the queued occurrence."""
    alphabet = ("idle", "service", offer(7), offer(11))
    for capacity in (1, 2, 3):
        for rank in range(capacity):
            for gap in (1, 2):
                for ticks in product(alphabet, repeat=(rank + 1) * gap):
                    yield case(capacity, [7] * rank, 7, gap, ticks)


def controls():
    return {
        "zero-capacity": case(0, [], 0, 1, ["service"]),
        "zero-gap": case(1, [], 0, 0, []),
        "invalid-seed": case(1, [1, 2], 0, 1, ["service"]),
        "rejected": case(1, [7], 7, 1, ["service"]),
        "no-horizon": case(1, [], 7, 3, []),
        "short": case(2, [7], 7, 2, ["idle", "service", "idle"]),
        "short-served": case(1, [], 0, 3, ["service"]),
        "middle-gap": case(2, [7], 7, 2, ["service", "idle", "idle", "service"]),
        "stalled": case(1, [], 7, 4, [offer(7)] * 4),
        "deadline": case(3, [7, 7], 7, 2, [offer(8), "service", offer(9), "service", "idle", "service"]),
        "long": case(8, list(range(7)), 7, 4, ["idle", offer(0), "idle", "service"] * 8),
        "ignore-suffix": case(1, [], 0, 1, ["service", offer(8), "idle"]),
    }


def observe(trial):
    """Trace a marked occurrence and count consecutive ticks without service."""
    cap, gap = trial["capacity"], trial["gap"]
    ahead = trial["ahead"]
    if not cap or len(ahead) > cap or not gap:
        return dict(result="invalid", served=None, popped=[], queue=[])
    if len(ahead) == cap:
        return dict(result="full", served=None, popped=[], queue=ahead)
    queue = deque((x, False) for x in ahead)
    queue.append((trial["item"], True))
    deadline = len(queue) * gap
    ticks = trial["ticks"][:deadline]
    longest = silence = 0
    popped, served = [], None
    for tick, choice in enumerate(ticks, 1):
        if choice == "service":
            silence = 0
            if queue:
                x, target = queue.popleft()
                popped.append(x)
                if target:
                    served = tick
        else:
            silence += 1
            longest = max(longest, silence)
            if choice != "idle" and len(queue) < cap:
                queue.append((choice["offer"]["item"], False))
    result = "short" if len(ticks) < deadline else "gap" if longest >= gap else "covered"
    require(result != "covered" or served is not None, "lost scheduled item")
    return dict(result=result, served=served, popped=popped, queue=[x for x, _ in queue])


def compare(cases, output):
    lines = output.splitlines()
    require(output.endswith(b"\n") and len(lines) == len(cases), "incomplete C2 comparison")
    results = Counter()
    for i, (trial, line) in enumerate(zip(cases, lines, strict=True)):
        answer = json.loads(line, object_pairs_hook=unique_object, parse_float=evidence.reject_number,
                            parse_constant=evidence.reject_number)
        expected = observe(trial)
        require(evidence.canonical(answer) == evidence.canonical(dict(caseId=i, **expected)),
                f"C2 disagreement at schedule {i}")
        results[expected["result"]] += 1
    return dict(results)


def exercise(compiler, root, work):
    with phase("c2.service") as details:
        work.mkdir()
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
        inputs["tools/fifo_progress.py"] = (native.ROOT / "tools/fifo_progress.py").read_bytes()
        for module in MODEL[:-1]:
            build(module)
        cases = [*exhaustive(), *controls().values()]
        data = evidence.canonical(cases)
        require(len(data) <= evidence.MAX_RECORD, "oversized C2 corpus")
        path = work / "progress.json"
        path.write_bytes(data)
        output = execute(stage(MODEL[-1]), cwd=work, limit=evidence.MAX_RECORD)
        results = compare(cases, output)
        require(results == COUNTS, "incomplete C2 controls")
        require(path.read_bytes() == data and all((native.ROOT / name).read_bytes() == raw
                for name, raw in inputs.items()), "changed C2 inputs")
        details.update(cases=len(cases), results=results, subject=replay.identity(inputs),
                       corpus=sha256(data).hexdigest(), output=sha256(output).hexdigest())
        print(f"C2 matched {len(cases)} schedules, including {results['covered']} under bounded service.", flush=True)


def validate_measurement(observed):
    row = observed.get("c2.service")
    require(type(row) is dict and set(row) == {"cases", "results", "subject", "corpus", "output"}
            and all(trust.identity(row[name]) for name in ("subject", "corpus", "output"))
            and type(row["cases"]) is int and row["cases"] == sum(COUNTS.values())
            and evidence.canonical(row["results"]) == evidence.canonical(COUNTS),
            "incomplete C2 measurement")
