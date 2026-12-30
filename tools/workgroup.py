"""G1 launches and schedules for a CPU-only model of a tiled neighbour gather."""

from collections import Counter
from hashlib import sha256
from itertools import permutations

from tools import evidence, native, replay
from tools.benchmark import comparable, phase
from tools.repository import require

MODEL = ("Workgroup", "WorkgroupTests")
PHASES = ("g1.model", "g1.schedules")
GRID_LIMIT = 256
SLOT_LIMIT = 16


def event(group, lane, release=False):
    return dict(lane=dict(group=group, localId=lane), release=release)


def valid_nat(value):
    return type(value) is int and value >= 0


def reference(launch, events):
    """Track participation by group. Independently rotate padded slices for the output."""
    required = {"groups", "width", "slots", "capacity", "pad"}
    require(type(launch) is dict and set(launch) == required | {"input"}
            and all(valid_nat(launch[key]) for key in required)
            and type(launch["input"]) is list and all(map(valid_nat, launch["input"]))
            and type(events) is list, "malformed G1 trial")
    data, width, groups = launch["input"], launch["width"], launch["groups"]
    size = len(data)
    if not (1 <= width <= launch["slots"] <= SLOT_LIMIT and size <= launch["capacity"] <= GRID_LIMIT
            and groups == (size + width - 1) // width and groups <= GRID_LIMIT // width):
        return ["launch", []]
    if len(events) > 2 * GRID_LIMIT:
        return ["budget", []]

    waiting = [set(range(width)) for _ in range(groups)]
    remaining = [row.copy() for row in waiting]
    for e in events:
        require(type(e) is dict and set(e) == {"lane", "release"} and type(e["release"]) is bool
                and type(e["lane"]) is dict and set(e["lane"]) == {"group", "localId"}
                and all(map(valid_nat, e["lane"].values())), "malformed G1 event")
        group, lane = e["lane"]["group"], e["lane"]["localId"]
        if group >= groups or lane >= width:
            return ["lane", []]
        todo = remaining[group] if e["release"] else waiting[group]
        if lane not in todo:
            return ["duplicate", []]
        if e["release"] and waiting[group]:
            return ["barrier", []]
        todo.remove(lane)
    if any(remaining):
        return ["incomplete", []]

    output = []
    for start in range(0, size, width):
        tile = data[start:start + width]
        padded = tile + [launch["pad"]] * (width - len(tile))
        output.extend((padded[1:] + padded[:1])[:len(tile)])
    return ["ok", output + [None] * (launch["capacity"] - size)]


def launch(data, width, *, pad=999, spare=0):
    return dict(input=data, pad=pad, capacity=len(data) + spare, width=width,
                groups=(len(data) + width - 1) // width, slots=width)


def schedule(k, *, interleaved=False):
    groups, lanes = range(k["groups"]), range(k["width"])
    if interleaved:
        return [event(g, i, False) for i in lanes for g in groups] + [
            event(g, i, True) for g in reversed(groups) for i in reversed(lanes)]
    return [event(g, i, phase) for g in groups for phase in (False, True) for i in lanes]


def examples():
    # The last group has one active lane and two padded lanes. It must still synchronize.
    k = launch([10, 11, 12, 13], 3, pad=41, spare=2)
    good = schedule(k)
    yield "group-first", k, good
    yield "interleaved", k, schedule(k, interleaved=True)
    yield "skip-padding", k, good[:7] + good[9:]
    yield "early-release", k, good[:2] + [good[3], good[2]] + good[4:]
    yield "another-group", k, good[:2] + good[6:9] + [good[3]] + [good[2]] + good[4:6] + good[9:]
    yield "missing-inactive-release", k, good[:-1]
    yield "missing-arrival", k, good[:7]
    yield "inactive-first", k, good[:6] + [good[-1]] + good[6:-1]
    yield "duplicate-arrival", k, good[:2] + good[1:]
    yield "duplicate-release", k, good + [good[-1]]
    yield "unknown-group", k, [event(2, 0)] + good
    yield "out-of-range", k, [event(1, 3)] + good
    yield "schedule-budget", k, [event(0, 0)] * 513
    for name, changes in (("too-few", dict(groups=1)), ("too-many", dict(groups=3)),
                          ("zero-width", dict(width=0)), ("no-groups", dict(groups=0)),
                          ("short-shared", dict(slots=2)), ("excess-shared", dict(slots=17)),
                          ("width-limit", dict(width=17, slots=17, groups=1)),
                          ("short-output", dict(capacity=3)), ("oversized-output", dict(capacity=257))):
        yield name, k | changes, good
    yield "padded-overflow", launch(list(range(256)), 15), []
    yield "empty-extra-group", launch([], 2) | dict(groups=1), []


def trials():
    yield from examples()
    # Enumerate every event order for one full tile and one partially populated tile.
    for size in (2, 3):
        k = launch(list(range(size)), 3)
        for i, events in enumerate(permutations(schedule(k))):
            yield f"perm-{size}-{i}", k, list(events)
    for width in range(1, SLOT_LIMIT + 1):
        for size in (0, *range(width + 1, 2 * width + 1)):
            k = launch(list(range(size)), width, spare=2) | dict(slots=SLOT_LIMIT)
            for mix in (False, True):
                yield f"width-{width}-{size}-{mix}", k, schedule(k, interleaved=mix)
    for width in (1, 2, 8, 16):
        k = launch(list(range(GRID_LIMIT)), width)
        yield f"limit-{width}", k, schedule(k, interleaved=True)


def corpus():
    inputs = []
    lines = []
    results = Counter()
    for i, (_, k, events) in enumerate(trials()):
        inputs.append(dict(launch=k, events=events))
        answer = reference(k, events)
        results[answer[0]] += 1
        lines.append(evidence.canonical([i, answer]))
    data, expected = evidence.canonical(inputs), b"".join(lines)
    require(max(len(data), len(expected)) <= 2 * native.MAX_PACKET, "oversized G1 corpus")
    return data, expected, dict(results)


def sources(root):
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    inputs["tools/workgroup.py"] = (native.ROOT / "tools/workgroup.py").read_bytes()
    return inputs


def measurement(inputs, data, expected, results):
    return dict(subject=replay.identity(inputs), cases=sum(results.values()), results=results,
                corpus=sha256(data).hexdigest(), expected=sha256(expected).hexdigest())


def validate(observed):
    scope = measurement(sources(native.ROOT), *corpus())
    require(all(comparable(observed.get(name)) == comparable(scope) for name in PHASES),
            "incomplete G1 model or schedule measurements")


def exercise(compiler, root, work):
    work.mkdir()
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    inputs = sources(root)
    data, expected, results = corpus()
    scope = measurement(inputs, data, expected, results)
    with phase(PHASES[0], **scope):
        build(MODEL[0])
        driver = stage(MODEL[1])
    with phase(PHASES[1], **scope):
        path = work / "grid.json"
        path.write_bytes(data)
        actual = execute(driver, cwd=work, limit=len(expected))
        require(actual == expected, "G1 schedule disagreement")
        require(path.read_bytes() == data and all((native.ROOT / name).read_bytes() == raw
                                                  for name, raw in inputs.items())
                and all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"] for m in MODEL),
                "G1 inputs changed")
    print(f"G1 matched {scope['cases']} CPU schedules and launch controls.", flush=True)
