"""C3. Check every controlled two-thread observation against C1 and its actual operation order."""

from hashlib import sha256
from itertools import combinations

from examples.fifo_history import call, pop, push
from tools import a1, a4, evidence, fifo_checks, fifo_history, native, replay, trust
from tools.benchmark import phase
from tools.repository import require

COUNT = 1848
PHASES = ("c3.workers", "c3.histories")


def trials():
    for first in combinations(range(12), 6):
        second = tuple(i for i in range(12) if i not in first)
        for capacity in (1, 2):
            yield capacity, (first, second)


def turns(schedules):
    return b"".join(bytes([cap, *(int(i not in a) for i in range(12))]) for cap, (a, _) in schedules)


def histories(schedules, transcript):
    require(type(transcript) is bytes and len(transcript) == 4 * len(schedules), "incomplete C3 observations")
    for i, (cap, clocks) in enumerate(schedules):
        calls, steps = [], []
        for worker, ticks in enumerate(clocks):
            offset = 4 * i + 2 * worker
            accepted, value = transcript[offset:offset + 2]
            require(accepted <= 1 and value <= 2, "invalid C3 response")
            for j, action in enumerate((push(worker, bool(accepted)), pop(None if value == 2 else value))):
                start, execution, finish = ticks[3 * j:3 * j + 3]
                key = 2 * worker + j
                calls.append(call(key, worker, start, finish, action))
                steps.append((execution, key))
        history = dict(capacity=cap, calls=calls)
        # Feasibility alone could explain a changed run by swapping two overlapping calls.
        fifo_history.verify_order(history, [key for _, key in sorted(steps)])
        yield f"observed-{i}", history


def compare(schedules, transcript):
    cases = list(histories(schedules, transcript))
    # With one accepted push there is only one item. Forge a second successful removal.
    for _, history in cases:
        calls = history["calls"]
        outcomes = [calls[i]["action"]["push"]["ok"] for i in (0, 2)]
        if sum(outcomes) == 1:
            repeated = pop(outcomes.index(True))
            changed = [dict(c, action=repeated) if "pop" in c["action"] else c for c in calls]
            cases.append(("double-removal", dict(history, calls=changed)))
            break
    require(len(cases) == COUNT + 1 and fifo_history.diagnose(cases[-1][1]) == "impossible",
            "ineffective duplicate removal control")
    return cases


def exercise(compiler, root, work, run):
    work.mkdir()
    folder = native.ROOT / "profiles/queue"
    files = a4.read_crate(folder)
    require(set(files) == {"bounded.rs", "schedule.rs"}, "changed queue inventory")
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes()
              for name in ("FifoHistory", "FifoHistoryTests")}
    for name in ("tools/a1.py", "tools/a4.py", "tools/native.py", "tools/queue_schedule.py",
                 "tools/fifo_history.py", "tools/fifo_checks.py", "examples/fifo_history.py"):
        inputs[name] = (native.ROOT / name).read_bytes()
    schedules = list(trials())
    data = turns(schedules)
    require(len(schedules) == COUNT, "incomplete C3 schedules")
    context = evidence.canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    scope = dict(subject=replay.identity(dict(inputs, **files, context=context)), schedules=COUNT,
                 turns=sha256(data).hexdigest())
    path = work / "turns.bin"
    path.write_bytes(data)
    queue = work / "bounded.rs"
    queue.write_bytes(files["bounded.rs"])
    with phase(PHASES[0], **scope) as details:
        lines = files["schedule.rs"].decode("ascii").splitlines()
        slow, fast = a1.rust_outputs(run, work, lines, COUNT * 4)
        require(slow == fast and path.read_bytes() == data and queue.read_bytes() == files["bounded.rs"],
                "C3 worker mismatch")
        cases = compare(schedules, slow)
        scope.update(transcript=sha256(slow).hexdigest())
        details.update(scope)
    with phase(PHASES[1], **scope):
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        build("FifoHistory")
        raw = evidence.canonical([case for _, case in cases])
        require(len(raw) <= evidence.MAX_RECORD, "oversized C3 corpus")
        corpus = work / "histories.json"
        corpus.write_bytes(raw)
        output = execute(stage("FifoHistoryTests"), cwd=work, limit=evidence.MAX_RECORD)
        require(fifo_checks.compare(cases, output) == dict(feasible=COUNT, impossible=1)
                and corpus.read_bytes() == raw, "C3 check mismatch")
    require(a4.read_crate(folder) == files and all((native.ROOT / key).read_bytes() == value
            for key, value in inputs.items()), "changed C3 inputs")
    print(f"C3 checked {COUNT} observed FIFO histories and rejected a duplicate removal.", flush=True)


def validate(observed):
    row = observed.get(PHASES[0])
    require(type(row) is dict and set(row) == {"subject", "schedules", "turns", "transcript"}
            and all(trust.identity(row[k]) for k in ("subject", "turns", "transcript"))
            and type(row["schedules"]) is int and row["schedules"] == COUNT
            and row["turns"] == sha256(turns(trials())).hexdigest()
            and evidence.canonical(row) == evidence.canonical(observed.get(PHASES[1])),
            "inconsistent C3 observations")
