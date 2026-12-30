"""Cross-check reviewed scalar profiles under the pinned Rust and Lean toolchains."""

from copy import deepcopy
from hashlib import sha256
import json
from itertools import product
from math import prod

from tools import a1, a4, a5, d1, f3, native, r0, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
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


def signature_check(plan, spec_table=SPEC):
    require(set(plan["order"]) == set(spec_table) and len(plan["order"]) == len(spec_table), "wrong scalar scope")
    for name in plan["order"]:
        result, args, _ = spec_table[name]
        require(plan["functions"][name]["signature"] == dict(result=result, parameters=list(args)),
                "scalar signature changed")


def grids(order, spec_table=SPEC):
    cases, exhaustive = [], []
    for name in order:
        _, args, _ = spec_table[name]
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


def oracle(order, cases, spec_table=SPEC):
    values, counts = bytearray(), {"overflow": 0, "underflow": 0}
    for name, axes in zip(order, cases, strict=True):
        result, args, spec = spec_table[name]
        require(len(args) == len(axes) and all(axes), "missing scalar input domain")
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


def driver(order, cases, spec_table=SPEC, *, keyed=False):
    lines = ["#![forbid(unsafe_code)]", "use std::io::Write;", 'include!("lib.rs");',
             "fn main() { let mut out = Vec::new(); std::panic::set_hook(Box::new(|_| {}));"]
    for name, axes in zip(order, cases, strict=True):
        result, args, _ = spec_table[name]
        for i, (ty, axis) in enumerate(zip(args, axes, strict=True)):
            lines.append(f"for x{i} in {rust_axis(ty, axis)} {{")
        if keyed:
            lines.append(f'write!(&mut out, "{name} ").unwrap();')
            for i, ty in enumerate(args):
                value = f"u8::from(x{i})" if ty == "bool" else f"x{i}"
                lines.append('write!(&mut out, "{} ", ' + value + ').unwrap();')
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
    # Mutate call operands without changing the callee or declared result.
    args = rows[by_name["minimum"]][2]
    for code in (args[1:], [args[0], *args], [*args[:1], args[2], args[1], *args[3:]],
                 [*args[:-1], [a5.CALL, by_name["minimum"]]], [*args[:-1], [*args[-1], 0]]):
        altered = deepcopy(rows)
        altered[by_name["minimum"]][2] = code
        yield altered, altered

    for name, target, value in (
            ("below", (1, 1), 2),                    # signedness
            ("reflect", (1, 0), 5),                  # wrong result
            ("ceiling", (2, 0, 3), 2**128),          # literal out of range
            ("advance", (2, 3, 1), 3),               # wrong local type
            ("conditional", (2, 4, 1), 0),           # incompatible else arm
            ("debit", (2, 2, 0), a5.STORE + 1)):    # unknown opcode
        altered = deepcopy(rows)
        node = altered[by_name[name]]
        for index in target[:-1]:
            node = node[index]
        node[target[-1]] = value
        yield altered, altered


def audit(work, isolated, rows, subject):
    path = work / "expected.json"
    data = canonical(rows)
    require(len(data) <= native.MAX_PACKET, "oversized A5 table")
    for wanted, submitted in controls(rows):
        path.write_bytes(canonical(wanted))
        a1.replay_packet(work, isolated, "A5Replay.lean", canonical(submitted), "A5 table: kernel rejected proof")
    path.write_bytes(data)
    source = f3.replay_table(work, isolated, rows, data, target=False)
    report, lowered = f3.check_target(work, isolated, rows, data, subject)
    require(source == report, "source and target replay disagree about A5")
    return report, lowered


def fixture(work, run, name, profile, spec_table):
    folder, crate = native.ROOT / "profiles" / name, work / name
    crate.mkdir()
    with phase(name + ".extract", entries=len(spec_table)):
        files = a4.read_crate(folder)
        require(set(files) == {"lib.rs"}, f"unreviewed {name} source")
        source = crate / "lib.rs"
        source.write_bytes(files["lib.rs"])
        plan = profile.extract(a4.read_crate(crate), list(spec_table))
        signature_check(plan, spec_table)
        flags = r0.compiler_flags(native.HOST)
        run("rustc", *flags, "lib.rs", "-o", "lib.rmeta", cwd=crate)
        require((crate / "lib.rmeta").stat().st_size > 0, f"missing {name} metadata")

    def confirm():
        staged = storage.read_regular(source, r0.MAX_SOURCE, f"{name} source")
        require(files == a4.read_crate(folder) == {"lib.rs": staged}
                and plan == profile.extract(files, list(spec_table)), f"{name} source changed")

    return plan, flags, confirm


def corpus(work, execute, run, name, spec_table, plan, subject):
    order = plan["order"]
    (work / "expected.json").write_bytes(canonical(plan["program"]))
    cases, full = grids(order, spec_table)
    expected, faults = oracle(order, cases, spec_table)
    count = expected.count(b"\n")
    with phase(name + ".corpus", subject=subject, cases=count):
        grids_path = work / "grids.json"
        grid_data = canonical(cases)
        grids_path.write_bytes(grid_data)
        actual = execute(name.upper() + "Corpus.lean", cwd=work, limit=len(expected))
        require(actual == expected, f"{name} interpreter disagreement")
        rust = expected.replace(b"overflow", b"fault").replace(b"underflow", b"fault")
        for observed in a1.rust_outputs(run, work / name, driver(order, cases, spec_table), len(rust)):
            require(observed == rust, f"{name} Rust disagreement")
        require(storage.read_regular(grids_path, len(grid_data), f"{name} grid") == grid_data
                and native.read_packet(work / "expected.json", completed=True) == canonical(plan["program"]),
                f"{name} workload changed")
    return dict(exhaustive=full, cases=count, faults=faults, corpus=sha256(actual).hexdigest())


def exercise(work, stage, build, isolated, execute, run, parent):
    from tools import a6, a6_checks, d3

    inputs = {}

    def prepare(name, profile, spec_table, modules, scripts, tools):
        plan, flags, confirm = fixture(work, run, name, profile, spec_table)
        for module in modules:
            build(module)
        for module in scripts:
            stage(module)
        for module in (*modules, *scripts):
            inputs[f"lean/{module}.lean"] = (work / f"{module}.lean").read_bytes()
        for key in tools:
            inputs[key] = (native.ROOT / key).read_bytes()
        checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
        subject = replay.identity(dict(checker=checker.encode("ascii"), graph=canonical(plan), flags=canonical(flags)))
        return plan, confirm, checker, subject

    def finish(confirm):
        confirm()
        for key, value in inputs.items():
            require(storage.read_regular(native.ROOT / key, len(value), "scalar checker") == value,
                    "changed scalar checker")

    plan, confirm, checker, subject = prepare(
        "a5", a5, SPEC, (*f3.MODULES, "ScalarCorpus"), ("A5Corpus", "A5Replay", "A5SourceReplay"),
        ("tools/a4.py", "tools/a5.py", "tools/a5_checks.py", "tools/f3.py"))
    f3.exercise_calls(work, execute)
    order = plan["order"]
    result = corpus(work, execute, run, "a5", SPEC, plan, subject)
    with phase("a5.replay", subject=subject, entries=len(order)):
        report, lowered = audit(work, isolated, plan["program"], subject)
    d1.exercise(work, stage, build, isolated, plan["program"], lowered, checker)
    require(native.read_packet(work / "expected.json", completed=True) == canonical(plan["program"]),
            "changed A5 program after replay")
    result.update(profile=a5.PROFILE, subject=subject, checker=checker, report=report)
    finish(confirm)

    plan, confirm, checker, subject = prepare(
        "a6", a6, a6_checks.SPEC, ("A6", "A6Codec"), ("A6Corpus", "A6Replay"), ("tools/a6.py", "tools/a6_checks.py"))
    guarded = corpus(work, execute, run, "a6", a6_checks.SPEC, plan, subject)
    image = reference("artifact", storage.read_regular(work / "guarded.f3", native.MAX_PACKET, "A6 image"))
    guarded.update(profile=a6.PROFILE, subject=subject, checker=checker, image=image)
    with phase("a6.replay", subject=subject, entries=len(plan["order"]), image=image):
        guarded["report"] = a6_checks.audit(work, isolated, plan["program"])
    d3.exercise(work, stage, build, isolated, plan["program"], guarded)
    require(native.read_packet(work / "expected.json", completed=True) == canonical(plan["program"]),
            "changed A6 program after replay")
    finish(confirm)
    print("A6 guarded returns " + json.dumps(guarded, sort_keys=True), flush=True)
    from tools import a7
    a7.exercise(work, stage, build, execute, run, checker)
    from tools import scalar_pairs
    scalar_pairs.exercise(work, stage, execute, run, checker)
    return result, dict(lowered, cases=result["cases"], corpus=result["corpus"])
