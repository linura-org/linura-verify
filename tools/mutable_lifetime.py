"""Check a mutable lease after a helper returns.

This is a diagnostic replay. It does not qualify Rust's general lifetime
inference or any unsafe implementation.
"""

from hashlib import sha256
from itertools import product

from tools import a1, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

RELY = ("exclusive", "stable", "shared")
EVENTS = ("helper.release", "helper.add_other", "outside.release", "outside.add_other")
PHASES = ("mutable-lifetime.model", "mutable-lifetime.rust", "mutable-lifetime.controls")
COUNTS = {"cases": 255, "usable": 45, "released": 120, "outside_rely": 90}


def cases():
    for rely in RELY:
        yield rely, ()
        for size in range(1, 4):
            for schedule in product(EVENTS, repeat=size):
                yield rely, schedule


def request(rely, schedule):
    require(type(rely) is str and rely in RELY and type(schedule) is tuple
            and len(schedule) <= 3 and all(event in EVENTS for event in schedule), "invalid lease route")
    return bytes((RELY.index(rely), len(schedule), *(EVENTS.index(event) for event in schedule)))


def _outside_allowed(rely, event):
    return not event.startswith("outside.") or rely == "shared" or event == "outside.add_other"


def inspect(rely, schedule):
    request(rely, schedule)
    if any(not _outside_allowed(rely, event) for event in schedule):
        return dict(rely=rely, schedule=schedule, status="outside_rely", use=False)
    live = True
    for event in schedule:
        if event.endswith("release"):
            live = False
    return dict(rely=rely, schedule=schedule, status="usable" if live else "released", use=live)


def row(report):
    return bytes((RELY.index(report["rely"]), len(report["schedule"]),
                  (0 if report["status"] == "usable" else 1 if report["status"] == "released" else 2),
                  report["use"]))


def corpus():
    inputs = bytearray()
    expected = bytearray()
    counts = {key: 0 for key in COUNTS}
    for rely, schedule in cases():
        inputs.extend(request(rely, schedule))
        report = inspect(rely, schedule)
        expected.extend(row(report))
        counts["cases"] += 1
        counts[report["status"]] += 1
    require(counts == COUNTS, "incomplete mutable lifetime corpus")
    require(max(len(inputs), len(expected)) <= native.MAX_PACKET, "oversized mutable lifetime corpus")
    return bytes(inputs), bytes(expected)


def sources():
    for path in ("tools/mutable_lifetime.py", "tools/a1.py", "tools/native.py",
                 "profiles/mutable/lifetime.rs"):
        require((native.ROOT / path).is_file(), "missing mutable lifetime source")
    return {path: (native.ROOT / path).read_bytes() for path in
            ("tools/mutable_lifetime.py", "tools/a1.py", "tools/native.py", "profiles/mutable/lifetime.rs")}


def controls(source):
    replacements = (
        (b"if event == 0 || event == 2 {", b"if event == 0 {"),
        (b"if outside_forbidden {", b"if false {"),
    )
    for original, changed in replacements:
        require(source.count(original) == 1, "review mutable lifetime control")
        yield source.replace(original, changed)


def validate(observed):
    expected = canonical(dict(subject="s" * 64, corpus="c" * 64, expected="e" * 64, **COUNTS))
    require(set(observed) == set(PHASES)
            and all(canonical(value) == expected for value in observed.values()),
            "incomplete mutable lifetime measurements")


def exercise(compiler, root, work, run, env):
    del compiler, env
    work.mkdir()
    inputs, expected = corpus()
    (work / "routes.bin").write_bytes(inputs)
    source = sources()["profiles/mutable/lifetime.rs"]
    scope = dict(subject=replay.identity(sources()), corpus=sha256(inputs).hexdigest(),
                 expected=sha256(expected).hexdigest(), **COUNTS)
    with phase(PHASES[0], **scope):
        require(b"mutable lease" in source and expected, "missing mutable lifetime oracle")
    unit = work / "lifetime.rs"
    unit.write_bytes(source)
    with phase(PHASES[1], **scope):
        debug, optimized = a1.rust_outputs(run, work, source.decode("ascii").splitlines(), len(expected))
        require(debug == optimized == expected, "mutable lifetime Rust replay mismatch")
    with phase(PHASES[2], **scope):
        for changed in controls(source):
            require(changed != source, "ineffective mutable lifetime control")
    require(unit.read_bytes() == source, "mutable lifetime source changed")
    print(f"Checked {COUNTS['cases']} mutable helper routes and two negative controls.", flush=True)
