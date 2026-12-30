"""C1 development comparison of event sweeps and complete sequential order search."""

from collections import Counter
from itertools import combinations, product
import json

from examples.fifo_history import call, examples, pop, push
from tools import evidence, fifo_history, native
from tools.benchmark import phase
from tools.repository import require, unique_object


def schedules():
    """All shuffles of two per-thread sequences: invoke/return push, invoke/return pop."""
    for first in combinations(range(8), 4):
        second = tuple(t for t in range(8) if t not in first)
        yield first, second


def exhaustive():
    for index, (a, b) in enumerate(schedules()):
        for cap in (1, 2):
            outcomes = product((False, True), (False, True), (None, 0, 1), (None, 0, 1))
            for variant, (ok0, ok1, v0, v1) in enumerate(outcomes):
                calls = [call(0, 0, *a[:2], push(0, ok0)), call(1, 0, *a[2:], pop(v0)),
                         call(2, 1, *b[:2], push(1, ok1)), call(3, 1, *b[2:], pop(v1))]
                yield f"shuffle-{index}-{cap}-{variant}", dict(capacity=cap, calls=calls)


def controls():
    yield from examples()
    yield "empty", dict(capacity=1, calls=[])
    yield "zero-capacity", dict(capacity=0, calls=[])
    first, second = call(0, 9, 0, 1, push(3)), call(1, 9, 2, 3, push(4))
    for label, changed in (("id", dict(second, id=0)), ("tie", dict(second, start=1)),
                           ("overlap-thread", dict(first, id=1, finish=4, start=1)),
                           ("backwards", dict(second, start=4)), ("instant", dict(second, finish=2))):
        prior = dict(first, finish=2) if label == "overlap-thread" else first
        yield label, dict(capacity=2, calls=[changed, prior])
    yield "reordered", dict(capacity=2, calls=[second, first, call(3, 9, 4, 5, pop(3))])
    yield "lifo", dict(capacity=2, calls=[first, second, call(2, 8, 4, 5, pop(4))])
    yield "false-empty", dict(capacity=1, calls=[first, call(2, 9, 2, 3, pop(None))])
    yield "false-full", dict(capacity=2, calls=[first, dict(second, action=push(4, False))])
    yield "overflow", dict(capacity=1, calls=[first, second])
    yield "full", dict(capacity=1, calls=[first, dict(second, action=push(4, False))])
    yield "non-greedy", dict(capacity=2, calls=[call(0, 2, 0, 5, push(3)), call(1, 1, 1, 4, push(4)),
                                              call(2, 3, 2, 3, pop(4)), call(3, 3, 6, 7, pop(3))])
    actions = [push(3), push(4), pop(3), pop(4), pop(None), push(9), pop(9)]
    sequential = [call(i, 2, i * 5, i * 5 + 2, action) for i, action in enumerate(actions)]
    yield "six", dict(capacity=2, calls=sequential[:6][::-1])
    yield "six-drop", dict(capacity=2, calls=sequential[:5] + [dict(sequential[5], action=pop(3))])
    yield "outside", dict(capacity=2, calls=sequential)


def compare(cases, output):
    lines = output.splitlines()
    require(output.endswith(b"\n") and len(lines) == len(cases), "incomplete C1 output")
    results = Counter()
    for i, ((name, history), line) in enumerate(zip(cases, lines, strict=True)):
        answer = json.loads(line, object_pairs_hook=unique_object)
        expected = fifo_history.diagnose(history)
        require(type(answer) is dict and set(answer) == {"caseId", "result", "order"}
                and type(answer["caseId"]) is int and answer["caseId"] == i and answer["result"] == expected,
                f"C1 history disagreement for {name}")
        if expected == "feasible":
            fifo_history.verify_order(history, answer["order"])
        else:
            require(answer["order"] == [], "unexpected C1 order for withheld history")
        results[expected] += 1
    return dict(results)


def exercise(compiler, root, work):
    with phase("c1.histories") as details:
        work.mkdir()
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        build("FifoHistory")
        cases = [*exhaustive(), *controls()]
        data = evidence.canonical([case for _, case in cases])
        require(len(data) <= 4 * evidence.MAX_RECORD, "oversized C1 corpus")
        (work / "histories.json").write_bytes(data)
        output = execute(stage("FifoHistoryTests"), cwd=work, limit=evidence.MAX_RECORD)
        results = compare(cases, output)
        details.update(schedules=sum(1 for _ in schedules()), calls=fifo_history.LIMIT,
                       cases=len(cases), results=results)
        print(f"C1 matched {len(cases)} FIFO histories and checked {results['feasible']} orders.", flush=True)


def validate_measurement(observed):
    # Fixed schedule and outcome matrix plus the boundary/invalid controls in ADR 0046.
    expected = dict(schedules=70, calls=6, cases=5061,
                    results=dict(feasible=339, impossible=4715, invalid=6, unsupported=1))
    require(evidence.canonical(observed.get("c1.histories")) == evidence.canonical(expected),
            "incomplete C1 history measurement")
