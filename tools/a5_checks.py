"""Cross-check reviewed A5 signatures under the pinned Rust and Lean toolchains."""

from copy import deepcopy
from hashlib import sha256
from itertools import product
from math import prod

from tools import a1, a4, a5, native, r0, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

# The requirements, argument order and return types are fixed independently
# of the extractor. Signed and unsigned extrema are part of every grid.
SPEC = {
    "idle": ("()", (), lambda: 0),
    "ceiling": ("u128", (), lambda: 2**128 - 1),
    "below": ("bool", ("i8", "i8"), lambda x, y: int(x < y)),
    "advance": ("i8", ("i8", "i8", "bool"), lambda x, y, on: x + on * ((x < y) - (x > y))),
    "reflect": ("u16", ("u16",), lambda x: 65535 - x),
    "offset": ("i32", ("i32", "i32"), lambda x, y: x + y),
    "debit": ("u64", ("u64", "u64"), lambda x, y: x - y),
    "conditional": ("i64", ("bool", "i64", "i64"), lambda on, x, y: x + y if on else x),
    "select": ("i16", ("bool", "u32", "u32", "i16", "i16"), lambda on, x, y, a, b: a if on and x <= y else b),
    "choose": ("i128", ("u8", "u8", "i128", "i128", "()"), lambda x, y, a, b, _: a if x > y else b),
    "minimum": ("i128", (), lambda: -(2**127)),
}


def signature_check(plan):
    require(set(plan["order"]) == set(SPEC) and len(plan["order"]) == len(SPEC), "wrong A5 scope")
    for name in plan["order"]:
        result, args, _ = SPEC[name]
        require(plan["functions"][name]["signature"] == dict(result=result, parameters=list(args)),
                "A5 signature changed")


def grids(order):
    cases, exhaustive = [], []
    for name in order:
        _, args, _ = SPEC[name]
        domains = [a5.bounds(ty) for ty in args]
        full = prod(hi - lo + 1 for lo, hi in domains) <= 131072
        if full:
            exhaustive.append(name)
        axes = []
        for lo, hi in domains:
            if full:
                axes.append(list(range(lo, hi + 1)))
            else:
                axes.append(sorted(x for x in {lo, lo + 1, -1, 0, 1, hi - 1, hi} if lo <= x <= hi))
        cases.append(axes)
    return cases, exhaustive


def oracle(order, cases):
    values, counts = bytearray(), {"overflow": 0, "underflow": 0}
    for name, axes in zip(order, cases, strict=True):
        result, args, spec = SPEC[name]
        require(len(args) == len(axes) and all(axes), "missing A5 input domain")
        lo, hi = a5.bounds(result)
        for inputs in product(*axes):
            n = spec(*inputs)
            text = "overflow" if n > hi else "underflow" if n < lo else str(n)
            if text in counts:
                counts[text] += 1
            values.extend((text + "\n").encode("ascii"))
    return bytes(values), counts


def rust_axis(ty, values):
    if ty == "()":
        return "[()]"
    if ty == "bool":
        return "[false, true]"
    if len(values) > 16:
        return f"{ty}::MIN..={ty}::MAX"
    return "[" + ",".join(f"{v}{ty}" for v in values) + "]"


def driver(order, cases):
    lines = ["#![forbid(unsafe_code)]", "use std::io::Write;", 'include!("lib.rs");',
             "fn main() { let mut out = Vec::new(); std::panic::set_hook(Box::new(|_| {}));"]
    for name, axes in zip(order, cases, strict=True):
        result, args, _ = SPEC[name]
        for i, (ty, axis) in enumerate(zip(args, axes, strict=True)):
            lines.append(f"for x{i} in {rust_axis(ty, axis)} {{")
        call = name + "(" + ",".join(f"x{i}" for i in range(len(args))) + ")"
        if result == "()":
            call = "{ " + call + "; 0 }"
        elif result == "bool":
            call = f"u8::from({call})"
        lines.extend(["match std::panic::catch_unwind(|| " + call + ") {",
                      'Ok(v) => writeln!(&mut out, "{}", v).unwrap(),',
                      'Err(_) => writeln!(&mut out, "fault").unwrap(),', "}", "}" * len(args)])
    return [*lines, "std::io::stdout().write_all(&out).unwrap(); }"]


def controls(rows):
    # The same expected table must reject a different but well-typed program.
    # For ill-typed controls both sides change, so identity alone cannot reject.
    by_name = {row[0]: i for i, row in enumerate(rows)}
    altered = deepcopy(rows)
    altered[by_name["below"]][2][:2] = reversed(altered[by_name["below"]][2][:2])
    yield rows, altered
    for name, change in (("below", lambda r: r[1].__setitem__(1, 2)),
                         ("advance", lambda r: r[1].pop()),
                         ("reflect", lambda r: r[1].__setitem__(0, 5)),
                         ("ceiling", lambda r: r[2][0].__setitem__(3, 2**128)),
                         ("minimum", lambda r: r[2][-1].__setitem__(1, by_name["minimum"]))):
        altered = deepcopy(rows)
        change(altered[by_name[name]])
        yield altered, altered


def audit(work, isolated, rows):
    path = work / "expected.json"
    data = canonical(rows)
    require(len(data) <= native.MAX_PACKET, "oversized A5 table")
    for wanted, submitted in controls(rows):
        path.write_bytes(canonical(wanted))
        a1.replay_packet(work, isolated, "A5Replay.lean", canonical(submitted), "A5 table: kernel rejected proof")
    path.write_bytes(data)
    report = a1.replay_packet(work, isolated, "A5Replay.lean", data)
    require(type(report) is dict and set(report) == {"entries", "axioms"}
            and type(report["entries"]) is int and report["entries"] == len(rows)
            and replay.allowed_axioms(report["axioms"]), "incorrect A5 audit")
    return report


def exercise(work, stage, build, isolated, execute, run, parent):
    folder = native.ROOT / "profiles/a5"
    crate = work / "a5"
    crate.mkdir()
    with phase("a5.extract", entries=len(SPEC)):
        files = a4.read_crate(folder)
        require(set(files) == {"lib.rs"}, "unreviewed A5 source")
        source = crate / "lib.rs"
        source.write_bytes(files["lib.rs"])
        plan = a5.extract(a4.read_crate(crate), list(SPEC))
        signature_check(plan)
        flags = r0.compiler_flags(native.HOST)
        run("rustc", *flags, "lib.rs", "-o", "lib.rmeta", cwd=crate)
        require((crate / "lib.rmeta").stat().st_size > 0, "missing A5 metadata")
    for module in ("A5", "A5Codec"):
        build(module)
    for module in ("A5Corpus", "A5Replay"):
        stage(module)
    inputs = {f"lean/{m}.lean": (work / f"{m}.lean").read_bytes()
              for m in ("A5", "A5Codec", "A5Corpus", "A5Replay")}
    for key in ("tools/a4.py", "tools/a5.py", "tools/a5_checks.py"):
        inputs[key] = (native.ROOT / key).read_bytes()
    checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
    subject = replay.identity(dict(checker=checker.encode("ascii"), graph=canonical(plan), flags=canonical(flags)))
    order = plan["order"]
    with phase("a5.replay", subject=subject, entries=len(order)):
        report = audit(work, isolated, plan["program"])
    cases, full = grids(order)
    expected, faults = oracle(order, cases)
    count = expected.count(b"\n")
    with phase("a5.corpus", subject=subject, cases=count):
        grids_path = work / "grids.json"
        grids_path.write_bytes(canonical(cases))
        actual = execute("A5Corpus.lean", cwd=work, limit=len(expected))
        require(actual == expected, "A5 interpreter disagreement")
        rust = expected.replace(b"overflow", b"fault").replace(b"underflow", b"fault")
        for observed in a1.rust_outputs(run, crate, driver(order, cases), len(rust)):
            require(observed == rust, "A5 Rust disagreement")
        require(grids_path.read_bytes() == canonical(cases)
                and (work / "expected.json").read_bytes() == canonical(plan["program"]), "A5 workload changed")
    require(files == a4.read_crate(folder) and source.read_bytes() == files["lib.rs"], "A5 source changed")
    for key, value in inputs.items():
        require(storage.read_regular(native.ROOT / key, len(value), "A5 checker") == value, "changed A5 checker")
    return dict(profile=a5.PROFILE, subject=subject, checker=checker, report=report, exhaustive=full,
                cases=count, faults=faults, corpus=sha256(actual).hexdigest())
