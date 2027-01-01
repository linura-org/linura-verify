"""C4. Sweep invocation, execution, cancellation and response events in clock order."""

from collections import deque
from hashlib import sha256
from itertools import combinations, product

from examples.fifo_history import pop, push
from tools import evidence, fifo_history, native, reference_checks, replay
from tools.benchmark import phase
from tools.repository import require

PHASE = "c4.cancellation"
POINTS = ("start", "finish", "turn", "cancel")


def timeline(attempts):
    times, ids = {}, set()
    for i, x in enumerate(attempts):
        if (type(x) is not dict or set(x) != {*POINTS, "id", "thread", "item", "reply"}
                or not all(fifo_history.natural(x[k]) for k in ("id", "thread", "start", "finish"))
                or x["id"] in ids
                or (x["item"] is not None and not fifo_history.natural(x["item"]))
                or (x["reply"] is not None and not fifo_history.valid_action(x["reply"]))):
            return None
        ids.add(x["id"])
        for event in POINTS:
            tick = x[event]
            if tick is not None:
                if not fifo_history.natural(tick) or tick in times:
                    return None
                times[tick] = event, i
    return [times[t] for t in sorted(times)]


def sweep(capacity, attempts):
    """Return the exact remaining items. None denotes a refused trace."""
    if not fifo_history.natural(capacity) or capacity == 0 or type(attempts) is not list:
        return None
    events = timeline(attempts)
    if events is None:
        return None
    active, executed, canceled = {}, set(), set()
    queue = deque()
    last = -1
    for event, i in events:
        x = attempts[i]
        thread = x["thread"]
        if event == "start":
            if thread in active:
                return None
            active[thread] = i
        elif active.get(thread) != i:
            return None
        elif event == "cancel":
            canceled.add(i)
        elif event == "turn":
            if i in canceled or i <= last:
                return None
            last = i
            executed.add(i)
            if x["item"] is None:
                reply = pop(queue.popleft() if queue else None)
            else:
                ok = len(queue) < capacity
                if ok:
                    queue.append(x["item"])
                reply = push(x["item"], ok)
            if reply != x["reply"]:
                return None
        else:
            if i not in executed and (i not in canceled or x["reply"] is not None):
                return None
            del active[thread]
    return list(queue)


def attempt(key, item, mode, ticks):
    return dict(id=key, thread=key, item=item, start=ticks[0], finish=ticks[-1],
                turn=None if mode == "early" else ticks[1],
                cancel=None if mode == "ordinary" else ticks[-2], reply=None)


def populate(capacity, attempts):
    """Generate legal replies by testing C1 transitions in the supplied turn order."""
    queue = ()
    for x in attempts:
        if x["turn"] is None:
            continue
        item = x["item"]
        choices = [pop(None), *map(pop, queue)] if item is None else [push(item), push(item, False)]
        for reply in choices:
            after = fifo_history.transition(capacity, queue, reply)
            if after is not None:
                x["reply"], queue = reply, after
                break
        else:
            raise ValueError("no legal C1 transition")


def schedules(items=(1, None)):
    """Supply requests and event clocks without model-generated replies."""
    sizes = dict(ordinary=3, early=3, late=4)
    for left, right in product(sizes, repeat=2):
        ticks = range(sizes[left] + sizes[right])
        for a in combinations(ticks, sizes[left]):
            b = tuple(t for t in ticks if t not in a)
            for cap, item in product((1, 2), items):
                xs = [attempt(0, 0, left, a), attempt(1, item, right, b)]
                xs.sort(key=lambda x: (x["turn"] is None, x["turn"]))
                yield cap, xs


def shuffles():
    for cap, xs in schedules():
        populate(cap, xs)
        yield cap, xs


def controls():
    a = dict(attempt(0, 7, "late", [0, 3, 5, 9]), reply=push(7))
    b = dict(attempt(1, None, "late", [1, 4, 6, 8]), reply=pop(7))
    w = attempt(2, 7, "early", [2, 7, 10])
    yield "empty", 1, []
    yield "zero", 0, []
    yield "middle-withdrawal", 1, [a, w, b]
    yield "lost-read", 1, [a, dict(b, reply=None)]
    yield "lost-write", 1, [dict(a, reply=None), b]
    yield "spurious-read", 1, [w, b]
    yield "unsettled", 1, [dict(w, cancel=None)]
    yield "spurious-reply", 1, [dict(w, reply=push(7))]
    yield "wrong-kind", 1, [dict(a, reply=pop(None))]
    yield "wrong-item", 1, [dict(a, reply=push(0))]
    yield "early-turn", 1, [dict(a, cancel=2)]
    yield "after-end", 1, [dict(b, cancel=11, reply=pop(None))]
    yield "before-start", 1, [dict(b, turn=0, reply=pop(None))]
    yield "tied-turn", 1, [dict(a, cancel=3)]
    yield "tied-cancel", 1, [a, dict(w, cancel=5)]
    yield "reordered", 1, [dict(b, reply=pop(None)), a]
    yield "same-thread", 1, [a, dict(w, thread=0)]
    yield "same-id", 1, [a, dict(w, id=0)]
    yield "false-empty", 1, [a, dict(b, reply=pop(None))]
    yield "false-full", 1, [dict(a, reply=push(7, False))]
    yield "overflow", 1, [a, dict(b, item=7, reply=push(7))]
    yield "repeated", 2, [a, dict(b, item=7, reply=push(7))]
    yield "lost-failure", 1, [a, dict(b, item=7, reply=None)]
    yield "duplicate-read", 1, [a, b, dict(b, id=3, start=10, turn=12, cancel=13, finish=14)]


def corpus():
    rows = [(str(i), cap, xs) for i, (cap, xs) in enumerate(shuffles())]
    rows.extend(controls())
    return [(label, dict(capacity=cap, attempts=xs), dict(queue=sweep(cap, xs)))
            for label, cap, xs in rows]


def measurement(rows, data):
    inputs = {path: (native.ROOT / path).read_bytes() for path in (
        "lean/FifoHistory.lean", "lean/FifoCancellation.lean", "lean/FifoCancellationTests.lean",
        "tools/fifo_cancellation.py", "tools/fifo_history.py", "tools/reference_checks.py",
        "examples/fifo_history.py")}
    inputs["lean"] = evidence.canonical(native.lean_pin())
    return dict(subject=replay.identity(inputs), corpus=sha256(data).hexdigest(),
                cases=len(rows), accepted=sum(x["queue"] is not None for _, _, x in rows))


def exercise(compiler, root, work, run):
    with phase(PHASE) as details:
        work.mkdir()
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        build("FifoHistory")
        build("FifoCancellation")
        rows = corpus()
        data = evidence.canonical([case for _, case, _ in rows])
        require(len(data) <= 4 * evidence.MAX_RECORD, "oversized C4 corpus")
        path = work / "cancellation.json"
        path.write_bytes(data)
        output = execute(stage("FifoCancellationTests"), cwd=work, limit=evidence.MAX_RECORD)
        require(path.read_bytes() == data and output.endswith(b"\n"), "incomplete C4 replay")
        reference_checks.compare_fields(rows, output.splitlines(), stage="C4")
        details.update(measurement(rows, data))
        print(f"C4 matched {len(rows)} settled FIFO trials including refused traces.", flush=True)
    from tools import observed_cancellation
    observed_cancellation.exercise(work, execute, run, rows)


def validate(observed):
    rows = corpus()
    expected = measurement(rows, evidence.canonical([case for _, case, _ in rows]))
    require(expected["cases"] == 1184 and expected["accepted"] == 1163
            and evidence.canonical(observed.get(PHASE)) == evidence.canonical(expected),
            "incomplete C4 measurement")
