"""C4 observations from controlled, concurrent Rust workers with independently scheduled turns."""

from hashlib import sha256
from itertools import chain

from examples.fifo_history import pop, push
from tools import a1, a4, evidence, fifo_cancellation as model, native, reference_checks, replay
from tools.benchmark import phase
from tools.repository import require

BASELINE = 1160
COUNT = 1740
PAD = 255
EVENTS = ("start", "turn", "cancel", "finish")
PHASES = ("c4.workers", "c4.observed")


def schedules():
    return list(chain(model.schedules(), model.schedules((0,))))


def encode(plans):
    """Only requests and a schedule cross into Rust. Supply no predicted replies."""
    data = bytearray()
    for capacity, attempts in plans:
        items = {x["thread"]: x["item"] for x in attempts}
        data.extend([capacity, 2 if items[1] is None else items[1]])
        timeline = model.timeline(attempts)
        data.extend(4 * attempts[i]["thread"] + EVENTS.index(event) for event, i in timeline)
        data.extend([PAD] * (8 - len(timeline)))
    return bytes(data)


def reply(code, item):
    if code == 4:
        return None
    if item is not None:
        require(code in (5, 6 + item), "wrong C4 push reply")
        return push(item, code == 5)
    require(8 <= code <= 10, "wrong C4 pop reply")
    return pop(None if code == 8 else code - 9)


def decode(index, plan, record):
    capacity, requests = plan
    attempts = [dict(x) for x in requests]
    timeline = model.timeline(attempts)
    require(type(record) is bytes and len(record) == 12 and record[:2] == index.to_bytes(2, "little")
            and record[2 + len(timeline):10] == bytes([PAD]) * (8 - len(timeline)),
            "wrong C4 trace framing")
    for tick, (event, i) in enumerate(timeline):
        code = record[2 + tick]
        call = attempts[i]
        if event == "finish":
            call["reply"] = reply(code, call["item"])
        else:
            expected = 0 if event == "start" else 1 if event == "turn" else 2 if call["turn"] is None else 3
            require(code == expected, "wrong C4 worker acknowledgement")
    remaining = model.sweep(capacity, attempts)
    require(remaining is not None and record[10:] == bytes(remaining + [PAD] * (2 - len(remaining))),
            "wrong C4 settlement or residual queue")
    return str(index), dict(capacity=capacity, attempts=attempts), dict(queue=remaining)


def reference(plans):
    """Reconstruct the expected transcript independently for the I1 validator."""
    result = bytearray()
    for index, (capacity, requests) in enumerate(plans):
        attempts = [dict(x) for x in requests]
        model.populate(capacity, attempts)
        result.extend(index.to_bytes(2, "little"))
        events = model.timeline(attempts)
        for event, i in events:
            x = attempts[i]
            if event != "finish":
                code = {"start": 0, "turn": 1, "cancel": 2 if x["turn"] is None else 3}[event]
            elif x["reply"] is None:
                code = 4
            elif x["item"] is not None:
                code = 5 if x["reply"]["push"]["ok"] else 6 + x["item"]
            else:
                value = x["reply"]["pop"]["value"]
                code = 8 if value is None else 9 + value
            result.append(code)
        remaining = model.sweep(capacity, attempts)
        result.extend([PAD] * (8 - len(events)))
        result.extend(remaining + [PAD] * (2 - len(remaining)))
    return bytes(result)


def controls(observed):
    """Require Lean to reject each lost late reply and a fabricated withdrawal reply."""
    found = {}
    for _, case, _ in observed:
        for i, x in enumerate(case["attempts"]):
            if x["cancel"] is None:
                continue
            if x["turn"] is None:
                name = "withdrawn"
            elif x["item"] is None:
                name = "empty" if x["reply"] == pop(None) else "removed"
            else:
                name = "accepted" if x["reply"]["push"]["ok"] else "full"
            if name in found:
                continue
            wrong = list(case["attempts"])
            fabricated = pop(None) if x["item"] is None else push(x["item"])
            wrong[i] = dict(x, reply=None if x["turn"] is not None else fabricated)
            require(model.sweep(case["capacity"], wrong) is None, "ineffective C4 reply mutation")
            found[name] = name, dict(case, attempts=wrong), dict(queue=None)
    require(set(found) == {"withdrawn", "empty", "removed", "accepted", "full"}, "missing C4 control")
    return list(found.values())


def compare(plans, transcript, baseline):
    require(len(plans) == COUNT and type(transcript) is bytes and len(transcript) == COUNT * 12,
            "incomplete C4 worker observations")
    observed = [decode(i, plan, transcript[12*i:12*i+12]) for i, plan in enumerate(plans)]
    # The original 1,160 histories already went through Lean. Require exact
    # byte equality and replay only the extra histories and damaged replies.
    require(evidence.canonical(observed[:BASELINE]) == evidence.canonical(baseline[:BASELINE]),
            "Rust and C4 baseline diverged")
    return observed[BASELINE:] + controls(observed)


def inputs():
    files = a4.read_crate(native.ROOT / "profiles/cancellation")
    require(set(files) == {"observe.rs", "settlement.rs"}, "changed C4 worker inventory")
    for name in ("profiles/queue/bounded.rs", "tools/a1.py", "tools/a4.py", "tools/native.py",
                 "tools/observed_cancellation.py", "tools/fifo_cancellation.py", "tools/fifo_history.py",
                 "tools/reference_checks.py", "examples/fifo_history.py", "lean/FifoHistory.lean",
                 "lean/FifoCancellation.lean", "lean/FifoCancellationTests.lean"):
        files[name] = (native.ROOT / name).read_bytes()
    files["context"] = evidence.canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return files


def measurement(files, schedule, transcript, extra):
    return dict(subject=replay.identity(files), schedules=COUNT, additional=len(extra), refusals=5,
                events=sha256(schedule).hexdigest(), transcript=sha256(transcript).hexdigest(),
                extra=sha256(evidence.canonical(extra)).hexdigest())


def exercise(work, execute, run, baseline):
    plans = schedules()
    files = inputs()
    data = encode(plans)
    rust = work / "workers"
    rust.mkdir()
    staged = {"bounded.rs": files["profiles/queue/bounded.rs"], "settlement.rs": files["settlement.rs"],
              "c4.bin": data}
    for path, content in staged.items():
        (rust / path).write_bytes(content)
    with phase(PHASES[0]) as details:
        lines = files["observe.rs"].decode("ascii").splitlines()
        slow, fast = a1.rust_outputs(run, rust, lines, COUNT * 12)
        require(fast == slow and all((rust / path).read_bytes() == value for path, value in staged.items())
                and (rust / "__driver.rs").read_bytes() == "\n".join(lines).encode("ascii"),
                "C4 worker inputs or results changed")
        rows = compare(plans, slow, baseline)
        scope = measurement(files, data, slow, rows)
        details.update(scope)
    with phase(PHASES[1], **scope):
        corpus = evidence.canonical([case for _, case, _ in rows])
        require(len(corpus) <= evidence.MAX_RECORD, "oversized C4 worker corpus")
        extra = work / "observed"
        extra.mkdir()
        path = extra / "cancellation.json"
        path.write_bytes(corpus)
        driver = work / "FifoCancellationTests.lean"
        require(driver.read_bytes() == files["lean/FifoCancellationTests.lean"], "different C4 checker")
        output = execute(driver, cwd=extra, limit=evidence.MAX_RECORD)
        require(path.read_bytes() == corpus and output.endswith(b"\n") and inputs() == files
                and driver.read_bytes() == files["lean/FifoCancellationTests.lean"],
                "changed C4 worker replay")
        reference_checks.compare_fields(rows, output.splitlines(), stage="C4 workers")
    print(f"C4 checked {COUNT} Rust schedules, including equal writes, and rejected five reply mutations.", flush=True)


def validate(observed):
    plans = schedules()
    expected = reference(plans)
    rows = compare(plans, expected, model.corpus())
    scope = measurement(inputs(), encode(plans), expected, rows)
    require(len(rows) == 585 and all(evidence.canonical(observed.get(name)) == evidence.canonical(scope)
                                     for name in PHASES), "incomplete C4 worker measurements")
