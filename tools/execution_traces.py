"""Ordered scalar call observations. Diagnostic only, including a complete match."""

from functools import partial
from hashlib import sha256
from itertools import product, zip_longest
import platform

from tools import a1, a5_checks, f3, native, storage, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

PROFILES = ("plain", "early")
LEVELS = ("0", "3")
FLAGS = ("--edition=2024", "--target", native.HOST, "-C", "target-cpu=x86-64",
         "-C", "panic=unwind", "-C", "overflow-checks=yes")
FEATURES = ['target_feature="' + name + '"' for name in ("fxsr", "sse", "sse2")]
REPRODUCER = "profiles/trace/reproduce.rs"
FAULT = "shift_u8 0 0 fault"
WRONG = "shift_u8 0 0 0"


def freeze(names, axes, expected):
    """Use the oracle's coordinate system, independent of both drivers."""
    keys = [" ".join(map(str, (name, *args))) for name, grid in zip(names, axes, strict=True)
            for args in product(*grid)]
    require(keys and len(set(keys)) == len(keys), "empty or duplicate scalar cases")
    return list(zip(keys, expected.decode("ascii").splitlines(), strict=True))


def project(value):
    return "fault" if value in ("overflow", "underflow") else value


def reference(cases, *, linked):
    if linked:
        return [f"{profile} {key} {value} {value}" for profile in PROFILES for key, value in cases]
    return [f"{key} {project(value)}" for key, value in cases]


def first_difference(expected, actual):
    """Compare coordinates as well as outcomes, preserving missing and extra calls."""
    lines = actual.decode("ascii").split("\n")
    if lines[-1]:
        lines[-1] += " <truncated>"
    else:
        lines.pop()
    for index, (want, got) in enumerate(zip_longest(expected, lines)):
        if want != got:
            return dict(index=index, expected=want, observed=got)


def check(label, expected, actual):
    mismatch = first_difference(expected, actual)
    if mismatch:
        raise ValueError(f"{label} first divergence " + canonical(mismatch).decode("ascii").strip())


def observer(name, args, *, inject=False):
    before = [f'write!(&mut out, "{name} ").unwrap();']
    for i, ty in enumerate(args):
        value = f"u8::from(x{i})" if ty == "bool" else f"x{i}"
        before.append('write!(&mut out, "{} ", ' + value + ').unwrap();')
    faults = []
    if inject and name == "shift_u8":
        faults.append('Err(_) if x0 == 0 && !x1 => writeln!(&mut out, "0").unwrap(),')
    return before, faults


def driver(names, axes, spec, *, inject=False):
    lines = a5_checks.driver(names, axes, spec, observe=partial(observer, inject=inject))
    return "\n".join(lines).encode("ascii")


def conditions(run, work):
    version = run("rustc", "-vV", limit=4096, cwd=work)
    require(f"host: {native.HOST}" in version.decode("ascii").splitlines()
            and f"release: {native.rust_pin()}" in version.decode("ascii").splitlines(), "trace compiler mismatch")
    cfg = run("rustc", *FLAGS, "--print", "cfg", limit=4096, cwd=work).decode("ascii").splitlines()
    require(sorted(line for line in cfg if line.startswith("target_feature=")) == FEATURES,
            "unexpected scalar target features")
    return sha256(version).hexdigest()


def native_run(run, folder, source, harness, level, count):
    """Use relative names so binary identities survive a fresh temporary directory."""
    folder.mkdir()
    files = {"lib.rs": source, "driver.rs": harness}
    for path, data in files.items():
        (folder / path).write_bytes(data)
    run("rustc", *FLAGS, "-C", f"opt-level={level}", "driver.rs", "-o", "calls", cwd=folder)
    image = folder / "calls"
    limit = 16 << 20
    data = storage.read_regular(image, limit, "scalar executable")
    require(0 < len(data) <= limit, "invalid scalar executable size")
    actual = run(image, limit=count * 128, cwd=folder)
    require(storage.read_regular(image, limit, "scalar executable") == data and
            all(storage.read_regular(folder / path, len(raw), path) == raw for path, raw in files.items()),
            "scalar executable or inputs changed")
    return actual, sha256(data).hexdigest()


def fault_control(expected, injected, reduced):
    index = expected.index(FAULT)
    first = first_difference(expected, injected)
    require(first == dict(index=index, expected=FAULT, observed=WRONG), "wrong first scalar divergence")
    check("injected observer", [*expected[:index], WRONG, *expected[index+1:]], injected)
    check("single call", [WRONG], reduced)
    return first


def packet(lines):
    return canonical([row.rsplit(" ", 1) for row in lines])


def substitution(work, isolated, rows, matched):
    """Exercise the real positive and negative paths with one unchanged expected table."""
    table = canonical(rows)
    path = work / "expected.json"
    path.write_bytes(table)
    f3.replay_table(work, isolated, rows, table, target=False)
    a1.replay_packet(work, isolated, "A5SourceReplay.lean", matched, "invalid A5 row")
    require(native.read_packet(path, completed=True) == table, "changed scalar replay expectation")


def current_host():
    return dict(kernel=platform.release(), arch=platform.machine(), python=platform.python_version())


def record(scope, compiler, images, linked, rust, matched, first, *, host):
    return dict(scope, compiler=compiler, flags=list(FLAGS), levels=list(LEVELS), features=FEATURES, images=images,
                kernel=host["kernel"], arch=host["arch"], python=host["python"],
                rust=native.rust_pin(), lean=native.lean_pin()[0],
                linked=sha256(linked).hexdigest(), native=sha256(rust).hexdigest(),
                offered=sha256(matched).hexdigest(), divergence=first)


def validate(observed, environment, *, live):
    from tools import scalar_pairs as pairs

    lean, archive, _ = native.lean_pin()
    require(type(environment) is dict and environment.get("lean") == lean
            and environment.get("lean_archive") == archive and environment.get("rust") == native.rust_pin()
            and environment.get("arch") == native.HOST.split("-")[0], "trace toolchain or target mismatch")
    host = {key: environment.get(key) for key in ("kernel", "arch", "python")}
    require(all(type(value) is str and value.strip() for value in host.values()), "invalid trace host")
    if live:
        require(host == current_host(), "trace worker differs from current host")

    names = sorted([*pairs.ROOTS, pairs.EXTRA])
    axes, expected, _ = pairs.grid(names)
    cases = freeze(names, axes, expected)
    rust = reference(cases, linked=False)
    scope = observed.get("scalar.rust")
    row = observed.get("trace.controls")
    keys = {key + level for key in PROFILES for level in LEVELS} | {"injected3", "reduced3"}
    require(type(scope) is dict and type(row) is dict and trust.identity(row.get("compiler"))
            and type(row.get("images")) is dict and set(row["images"]) == keys
            and all(trust.identity(digest) for digest in row["images"].values()), "incomplete trace runs")

    def encoded(lines):
        return ("\n".join(lines) + "\n").encode("ascii")

    first = dict(index=rust.index(FAULT), expected=FAULT, observed=WRONG)
    expected = record(scope, row["compiler"], row["images"], encoded(reference(cases, linked=True)),
                      encoded(rust), packet(rust), first, host=host)
    require(comparable(row) == comparable(expected) == comparable(observed.get("trace.q09")),
            "inconsistent trace controls or replay")


def builds(sources, inputs, count):
    """Use one compilation matrix for the suite and the offline repeat."""
    jobs = {key + level: (sources[key], inputs["observer"], level, count)
            for key in PROFILES for level in LEVELS}
    jobs["injected3"] = (sources["plain"], inputs["injected"], "3", count)
    jobs["reduced3"] = (sources["plain"], inputs[REPRODUCER], "3", 1)
    return jobs


def exercise(work, isolated, run, scope, sources, inputs, rows, cases, linked):
    expected = reference(cases, linked=False)
    outputs, images = {}, {}
    jobs = builds(sources, inputs, len(cases))
    with phase("scalar.rust", **scope):
        compiler = conditions(run, work)
        for key in PROFILES:
            for level in LEVELS:
                label = key + level
                outputs[label], images[label] = native_run(run, work / label, *jobs[label])
                check(label, expected, outputs[label])
    with phase("trace.controls") as details:
        bad, images["injected3"] = native_run(run, work / "injected3", *jobs["injected3"])
        reduced, images["reduced3"] = native_run(run, work / "reduced3", *jobs["reduced3"])
        first = fault_control(expected, bad, reduced)
        actual = outputs["plain3"]
        matched = packet(actual.decode("ascii").splitlines())
        details.update(record(scope, compiler, images, linked, actual, matched, first, host=current_host()))
    with phase("trace.q09", **details):
        substitution(work, isolated, rows, matched)
    print("Scalar trace diagnostic " + canonical(details).decode("ascii").strip(), flush=True)
