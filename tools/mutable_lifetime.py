"""Diagnostic use of an original mutable lease after a bounded helper call."""

from hashlib import sha256
from itertools import product

from tools import a1, a4, mutable_checks, mutable_views as model, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.helper_lifetime import RELY
from tools.repository import require

EVENTS = ("helper.release", "helper.add_other", "outside.release", "outside.add_other")
PHASES = ("mutable-lifetime.model", "mutable-lifetime.rust", "mutable-lifetime.controls")
COUNTS = dict(cases=255, usable=34, released=106, outside_rely=115, missed_helper=61, missed_rely=115)
STATUS = ("usable", "released", "outside_rely")


def cases():
    for rely in RELY:
        for size in range(4):
            for schedule in product(EVENTS, repeat=size):
                yield rely, schedule


def request(rely, schedule):
    require(type(rely) is str and rely in RELY and type(schedule) is tuple and len(schedule) <= 3
            and all(type(e) is str and e in EVENTS for e in schedule), "invalid lease route")
    return bytes((RELY.index(rely), len(schedule), *(EVENTS.index(e) for e in schedule)))


def inspect(rely, schedule):
    request(rely, schedule)
    outside = [e for e in schedule if e.startswith("outside.")]
    if (rely == "exclusive" and outside) or (rely == "stable" and "outside.release" in outside):
        return dict(rely=rely, schedule=schedule, status="outside_rely", use=False)
    first, state = model.acquire(model.initial(0, [7, 9]), 0, 1)
    other, state = model.acquire(state, 1, 1)
    require(first and other, "lease acquisition failed")
    for event in schedule:
        if event.endswith(".release"):
            if model.read(state, first, 0) is not None:
                state = model.release(state, first)
        else:
            state = model.write(state, other, 0, model.read(state, other, 0) + 1)
    state = model.release(state, other)
    live = model.write(state, first, 0, 42)
    if live is not None:
        state = model.release(live, first)
    additions = sum(e.endswith(".add_other") for e in schedule)
    require(state.data == (42 if live else 7, 9 + additions) and model.close(state), "lost disjoint write")
    return dict(rely=rely, schedule=schedule, status="usable" if live else "released", use=live is not None)


def row(rely, schedule, status):
    return bytes((RELY.index(rely), len(schedule), STATUS.index(status), status == "usable"))


def corpus():
    inputs, good, missed_helper, missed_rely = (bytearray() for _ in range(4))
    counts = dict.fromkeys(COUNTS, 0)
    for rely, schedule in cases():
        inputs.extend(request(rely, schedule))
        status = inspect(rely, schedule)["status"]
        # Predict both complete faulty transcripts independently from the event sets.
        helper = ("outside_rely" if status == "outside_rely" else
                  "released" if "outside.release" in schedule else "usable")
        unchecked = "released" if any(e.endswith(".release") for e in schedule) else "usable"
        for stream, result in ((good, status), (missed_helper, helper), (missed_rely, unchecked)):
            stream.extend(row(rely, schedule, result))
        counts["cases"] += 1
        counts[status] += 1
        counts["missed_helper"] += status != helper
        counts["missed_rely"] += status != unchecked
    require(counts == COUNTS, "incomplete mutable lifetime corpus")
    require(max(len(inputs), len(good)) <= native.MAX_PACKET, "oversized mutable lifetime corpus")
    return bytes(inputs), bytes(good), bytes(missed_helper), bytes(missed_rely)


def sources():
    files = a4.read_crate(native.ROOT / "profiles/mutable_call")
    require(set(files) == {"lifetime.rs"}, "changed mutable caller inventory")
    files.update(mutable_checks.sources(native.ROOT))
    for path in ("tools/mutable_lifetime.py", "tools/helper_lifetime.py"):
        files[path] = (native.ROOT / path).read_bytes()
    return files


def controls(source):
    for original, changed in (
        (b"if event == 0 || event == 2 {", b"if event == 0 { continue; } if event == 2 {"),
        (b"if outside_forbidden {", b"if outside_forbidden && false {"),
    ):
        require(source.count(original) == 1, "review mutable lifetime control")
        yield source.replace(original, changed)


def measurement(files, inputs, answer, *faults):
    return dict(subject=replay.identity(files), corpus=sha256(inputs).hexdigest(),
                expected=sha256(answer).hexdigest(), faults=[sha256(f).hexdigest() for f in faults], **COUNTS)


def validate(observed):
    expected = canonical(measurement(sources(), *corpus()))
    require(all(canonical(observed.get(name)) == expected for name in PHASES),
            "incomplete mutable lifetime measurements")


def exercise(work, run):
    work.mkdir()
    files = sources()
    with phase(PHASES[0]) as details:
        inputs, answer, *faults = corpus()
        details.update(measurement(files, inputs, answer, *faults))
    views = work / "views.rs"
    views.write_bytes(files["views.rs"])
    path = work / "routes.bin"
    path.write_bytes(inputs)

    def check(code, expected):
        debug, optimized = a1.rust_outputs(run, work, code.decode("ascii").split("\n"), len(expected))
        require(debug == optimized == expected, "mutable lifetime Rust replay mismatch")
        require(path.read_bytes() == inputs and views.read_bytes() == files["views.rs"]
                and (work / "__driver.rs").read_bytes() == code, "changed mutable caller inputs")

    source = files["lifetime.rs"]
    with phase(PHASES[1], **details):
        check(source, answer)
    with phase(PHASES[2], **details):
        for changed, expected in zip(controls(source), faults, strict=True):
            require(changed != source and expected != answer, "ineffective mutable lifetime control")
            check(changed, expected)
    require(files == sources(), "changed mutable caller checkout")
    print(f"Checked {COUNTS['cases']} mutable helper routes and two negative controls.", flush=True)
