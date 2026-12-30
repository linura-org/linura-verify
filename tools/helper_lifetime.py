"""Compare lifetime through a helper under specific interference assumptions."""

from collections import Counter
from hashlib import sha256
from itertools import product
import json

from tools import a1, a4, native, replay, shared_views, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

MODEL = (*shared_views.MODEL[:-1], "FifoHistory", "HelperLifetime", "HelperResources", "HelperLifetimeTests")
DRIVERS = ("tools/helper_lifetime.py", "tools/shared_views.py", "tools/a1.py", "tools/a4.py", "tools/native.py")
PHASES = ("helper.model", "helper.rust", "helper.controls")
RESOURCES = ("view", "ticket", "unavailable")
RELY = ("exclusive", "stable", "shared")
ACTIONS = ("release", "add_other", "release_other")
EVENTS = tuple(actor + "." + op for actor in ("helper", "outside") for op in ACTIONS)
OUTCOMES = ("usable", "released", "bypass", "unavailable", "outside_rely", "impossible")
COUNTS = dict(cases=9339, usable=217, released=566, bypass=6, unavailable=3, outside_rely=4416,
              impossible=4131, stale=566, masked=1581, zero_unbounded=3, helper_release=388, outside_release=178)


def cases():
    for resource, rely in product(RESOURCES[:2], RELY):
        for size in range(5):
            for schedule in product(EVENTS, repeat=size):
                yield resource, rely, True, schedule
        yield resource, rely, False, ()
    for rely in RELY:
        yield "unavailable", rely, True, ()


def request(resource, rely, enters, schedule):
    require(type(resource) is str and type(rely) is str and type(enters) is bool and type(schedule) is tuple
            and len(schedule) <= 255 and all(type(e) is str for e in schedule), "bad caller route")
    return bytes((RESOURCES.index(resource), RELY.index(rely), enters, len(schedule),
                  *(EVENTS.index(e) for e in schedule)))


def _execute(resource, rely, enters, schedule, *, omit_outside=False, zero_unbounded=False):
    """Use a set of live serials or a sequence of FIFO obligations."""
    if not enters:
        return "bypass"
    if resource == "unavailable" and not zero_unbounded:
        return "unavailable"
    outside = [e for e in schedule if e.startswith("outside.")]
    if (rely == "exclusive" and outside) or (rely == "stable" and "outside.release" in outside):
        return "outside_rely"
    loans, serial, queue = {0}, 0, [17]
    for event in schedule:
        actor, op = event.split(".")
        if omit_outside and actor == "outside":
            continue
        if resource == "view":
            if op == "add_other":
                serial += 1
                loans.add(serial)
            else:
                key = 0 if op == "release" else 1
                if key not in loans:
                    return "impossible"
                loans.remove(key)
        elif op == "add_other":
            if resource == "ticket" and len(queue) == 2:
                return "impossible"
            queue.append(18)
        elif not queue or queue.pop(0) != (17 if op == "release" else 18):
            return "impossible"
    live = 0 in loans if resource == "view" else queue[:1] == [17]
    return "usable" if live else "released"


def inspect(resource, rely, enters, schedule):
    """Check both alternatives and retain a specific violating release, if present."""
    request(resource, rely, enters, schedule)
    baseline = _execute(resource, rely, True, ())
    selected = _execute(resource, rely, enters, schedule)
    report = dict(resource=resource, rely=rely, dominates=enters, baseline=baseline, selected=selected,
                  all_usable=baseline == selected == "usable")
    if selected == "released":
        index, = [i for i, event in enumerate(schedule) if event.endswith(".release")]
        report.update(index=index, release=schedule[index])
    return report


def row(baseline, selected, enters):
    return bytes((enters, OUTCOMES.index(baseline), OUTCOMES.index(selected), baseline == selected == "usable"))


def corpus():
    inputs, good, stale, masked, unbounded = (bytearray() for _ in range(5))
    counts = Counter()
    for case in cases():
        inputs.extend(request(*case))
        report = inspect(*case)
        baseline, status, enters = report["baseline"], report["selected"], report["dominates"]
        answer = row(baseline, status, enters)
        unchecked = row(baseline, "usable" if status == "released" else status, enters)
        hidden = row(baseline, _execute(*case, omit_outside=True), enters)
        relaxed = answer
        if case[0] == "unavailable":
            relaxed = row(_execute(*case[:2], True, (), zero_unbounded=True),
                          _execute(*case, zero_unbounded=True), enters)
        good.extend(answer)
        stale.extend(unchecked)
        masked.extend(hidden)
        unbounded.extend(relaxed)
        counts["cases"] += 1
        counts[status] += 1
        counts["stale"] += unchecked != answer
        counts["masked"] += hidden != answer
        counts["zero_unbounded"] += relaxed != answer
        counts["helper_release"] += report.get("release") == "helper.release"
        counts["outside_release"] += report.get("release") == "outside.release"
    require(dict(counts) == COUNTS, "incomplete lifetime comparison")
    require(max(len(inputs), len(good)) <= native.MAX_PACKET, "oversized lifetime comparison")
    return bytes(inputs), bytes(good), bytes(stale), bytes(masked), bytes(unbounded)


def controls(source):
    for original, changed in ((b"if usable {", b"if usable || enters {"),
                              (b"apply(event % 3).ok_or(Failure::Impossible)?;",
                               b"if event < 3 { apply(event).ok_or(Failure::Impossible)?; }"),
                              (b"if q.len() >= capacity {", b"if capacity != 0 && q.len() >= capacity {")):
        require(source.count(original) == 1, "review the lifetime control")
        yield source.replace(original, changed)


def sources():
    files = a4.read_crate(native.ROOT / "profiles/lifetime")
    loans = a4.read_crate(native.ROOT / "profiles/borrow")
    require(set(files) == {"calls.rs"} and set(loans) == set(shared_views.RUST), "unexpected lifetime sources")
    return files | {"views.rs": loans["views.rs"]}


def validate(observed):
    require(set(PHASES) <= observed.keys(), "missing lifetime measurements")
    scope = observed[PHASES[0]]
    require(type(scope) is dict and set(scope) == {"subject", "corpus", "expected", *COUNTS}
            and all(type(scope[k]) is int and scope[k] == v for k, v in COUNTS.items())
            and all(trust.identity(scope[k]) for k in ("subject", "corpus", "expected"))
            and all(comparable(observed[name]) == comparable(scope) for name in PHASES[1:]),
            "inconsistent lifetime measurements")


def exercise(compiler, root, work, run):
    files = sources()
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    inputs.update({p: (native.ROOT / p).read_bytes() for p in DRIVERS})
    context = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    data, answer, stale, masked, unbounded = corpus()
    scope = dict(subject=replay.identity(dict(inputs, **files, context=context)), corpus=sha256(data).hexdigest(),
                 expected=sha256(answer).hexdigest(), **COUNTS)
    work.mkdir()
    path = work / "routes.bin"
    path.write_bytes(data)
    stage, build, _, execute_module = native.lean_tools(compiler, root / "lean", work)
    with phase("helper.model", **scope):
        for module in MODEL[:-1]:
            build(module)
        actual = execute_module(stage(MODEL[-1]), cwd=work, limit=len(answer))
        require(actual == answer and path.read_bytes() == data, "lifetime model disagrees with oracle")

    unit = work / "views.rs"
    unit.write_bytes(files["views.rs"])

    def check(code, expected):
        driver = code.decode("ascii").splitlines()
        debug, optimized = a1.rust_outputs(run, work, driver, len(expected))
        require(debug == optimized == expected, "lifetime replay mismatch")
        require(path.read_bytes() == data and unit.read_bytes() == files["views.rs"], "lifetime inputs changed")

    source = files["calls.rs"]
    with phase("helper.rust", **scope):
        check(source, answer)
    with phase("helper.controls", **scope):
        for code, expected in zip(controls(source), (stale, masked, unbounded), strict=True):
            require(expected != answer, "ineffective lifetime control")
            check(code, expected)
    require(sources() == files and all((native.ROOT / name).read_bytes() == value
            for name, value in inputs.items()), "lifetime checkout changed")
    print("Helper lifetime " + json.dumps(scope, sort_keys=True), flush=True)
