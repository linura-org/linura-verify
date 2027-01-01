"""Diagnostic shared and exclusive calls borrowing the same whole owner."""

from itertools import product

from tools import a1, a4, native, replay, shared_views
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

KINDS = ("shared", "mutable")
EXPECTED = {
    ("shared", "shared"): "accepted",
    ("mutable", "mutable"): "rejected",
    ("shared", "mutable"): "rejected",
    ("mutable", "shared"): "rejected",
    ("shared", "release", "mutable"): "accepted",
    ("mutable", "release", "shared"): "accepted",
    ("shared", "update"): "rejected",
    ("mutable", "update"): "rejected",
}

PHASES = ("mixed.model", "mixed.rust", "mixed.controls")
REJECTIONS = {
    "shared_then_mutable": ("E0502", 6),
    "mutable_then_shared": ("E0502", 6),
    "update_shared": ("E0502", 6),
    "update_mutable": ("E0499", 6),
    "mutable_then_mutable": ("E0499", 6),
}


def inspect(events):
    require(type(events) is tuple and 1 <= len(events) <= 3, "invalid loan route")
    require(all(type(e) is str and e in KINDS + ("release", "update") for e in events),
            "unknown loan event")
    live = []
    for event in events:
        if event == "release":
            require(live, "release without loan")
            live.pop()
        elif event == "update":
            if live:
                return "rejected"
        elif live and (event == "mutable" or "mutable" in live):
            return "rejected"
        else:
            live.append(event)
    return "accepted"


def corpus():
    rows = {route: inspect(route) for route in product(KINDS, repeat=2)}
    for kind, other in (KINDS, KINDS[::-1]):
        for route in ((kind, "release", other), (kind, "update")):
            rows[route] = inspect(route)
    require(rows == EXPECTED, "mixed loan corpus drift")
    return rows


SHARED = "shared::acquire(&owner, 0, 1).unwrap()"
MUTABLE = "views::pair(&mut owner, (0, 1), (1, 0)).0.unwrap()"
UPDATE = "assert!(shared::update(&mut owner, 0, 9))"


def caller(first, second):
    # The final release keeps the original loan live across the marked call.
    return f"""mod shared;
mod views;
pub fn check() {{
    let mut owner = [3u8, 4u8];
    let first = {first};
    {second};
    first.release();
}}"""


def controls():
    return {
        "valid": caller(SHARED, SHARED + ".release()"),
        "shared_then_mutable": caller(SHARED, MUTABLE + ".release()"),
        "mutable_then_shared": caller(MUTABLE, SHARED + ".release()"),
        "update_shared": caller(SHARED, UPDATE),
        "update_mutable": caller(MUTABLE, UPDATE),
    }


def compiler_cases():
    cases = controls()
    cases["mutable_then_mutable"] = caller(MUTABLE, MUTABLE + ".release()")
    require(list(cases) == ["valid", *REJECTIONS], "incomplete mixed controls")
    return cases


def rejection(status, raw, label):
    require(status == 1 and label in REJECTIONS, "unexpected mixed loan failure")
    shared_views.check_diagnostic(raw, *REJECTIONS[label])


def sources():
    files = a4.read_crate(native.ROOT / "profiles/mixed_loans")
    require(set(files) == {"mixed.rs"}, "changed mixed caller inventory")
    for folder, name in (("mutable", "views.rs"), ("borrow", "shared.rs")):
        crate = a4.read_crate(native.ROOT / "profiles" / folder)
        require(set(crate) == {"views.rs", "corpus.rs"}, "changed loan source inventory")
        files[name] = crate["views.rs"]
    for path in ("tools/a1.py", "tools/a4.py", "tools/native.py", "tools/shared_views.py",
                 "tools/mixed_loans.py"):
        files[path] = (native.ROOT / path).read_bytes()
    files["context"] = canonical([native.HOST, native.rust_pin(), "2024", [0, 3], True])
    return files


def measurement(files):
    return dict(subject=replay.identity(files), routes=[[list(k), v] for k, v in corpus().items()],
                controls=list(compiler_cases()), output="9 7\n")


def validate(observed):
    expected = canonical(measurement(sources()))
    require(all(canonical(observed.get(name)) == expected for name in PHASES),
            "incomplete mixed observations")


def exercise(work, run, env):
    work.mkdir()
    files = sources()
    with phase(PHASES[0]) as details:
        details.update(measurement(files))
    for name in ("shared.rs", "views.rs"):
        (work / name).write_bytes(files[name])
    with phase(PHASES[1], **details):
        lines = files["mixed.rs"].decode("ascii").split("\n")
        debug, optimized = a1.rust_outputs(run, work, lines, 4)
        require(debug == optimized == details["output"].encode("ascii"), "mixed caller mismatch")
    with phase(PHASES[2], **details):
        shared_views.compile_cases(work, env, compiler_cases(), rejection)
    require(files == sources() and (work / "__driver.rs").read_bytes() == files["mixed.rs"]
            and all((work / name).read_bytes() == files[name] for name in ("shared.rs", "views.rs")),
            "changed mixed caller inputs")
    print("Checked eight loan routes, two Rust builds and five compiler rejections.", flush=True)
