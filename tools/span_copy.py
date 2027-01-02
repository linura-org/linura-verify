"""A10. Compare live disjoint lease copies with snapshots of the original owner."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, a4, mutable_checks, native, pair_program, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "mutable.copy"
APPROVED = "28b63ae1489a3d0a24d5174bb9a94584b7cce357a0df9edd539a335eba2e9b7b"
SITES = {
    "equivalent": (b"0..src.1", b"0..dst.1"),
    "short": (b"0..src.1", b"0..src.1.saturating_sub(1)"),
    "reverse": (b"from.read(i)", b"from.read(src.1 - i - 1)"),
    "first": (b"into.write(i, value)", b"into.write(0, value)"),
    "swapped": (b"pair(owner, src, dst)", b"pair(owner, dst, src)"),
    "empty": (b"if src.1 != dst.1", b"if src.1 == 0 || src.1 != dst.1"),
    "denied": (b"if src.1 != dst.1 {\n        return false;",
               b"if src.1 != dst.1 {\n        return true;"),
}


def project(code):
    if sha256(code).hexdigest() == APPROVED:
        return "strict"
    names = [name for name, (site, changed) in SITES.items() if code.count(changed) == 1
             and sha256(code.replace(changed, site)).hexdigest() == APPROVED]
    require(len(names) == 1, "unsupported lease copy")
    return names[0]


def trials():
    yield from pair_program.cases()
    for n in (8, 16, 255, 256):
        half = n // 2
        for size in (1, half-1, half):
            yield n, 0, size, n-size, size
            yield n, n-size, size, 0, size
        yield n, 0, half+1, half, half+1
        yield n, n, 0, n, 0
        yield n, pair_program.MAX, 1, 0, 1
        yield n, 0, pair_program.MAX, 1, pair_program.MAX


def observe(case, program):
    require(program in ("strict", *SITES), "unknown copy control")
    n, a, b, c, d = case
    original = bytes(range(n))
    if b != d:
        return bytes([program == "denied"]) + original
    if pair_program.sequential(*case) != 3 or (program == "empty" and b == 0):
        return b"\0" + original
    if program == "swapped":
        a, c = c, a
    data = bytearray(original)
    if program == "first" and b:
        data[c] = original[a+b-1]
    else:
        length = max(0, b-1) if program == "short" else b
        source = original[a:a+length]
        data[c:c+length] = source[::-1] if program == "reverse" else source
    return b"\1" + data


def programs(source):
    require(project(source) == "strict", "unapproved lease copy")
    result = {"strict": source}
    for key, (original, edited) in SITES.items():
        require(source.count(original) == 1, "wrong copy site")
        code = source.replace(original, edited)
        require(project(code) == key, "wrong copy projection")
        result[key] = code
    return result


def corpus():
    rows = list(trials())
    require(len(rows) == len(set(rows)) == 2318, "wrong lease copy corpus")
    packet = canonical([dict(zip("nabcd", row, strict=True)) for row in rows])
    data = b"".join(v.to_bytes(8, "little") for row in rows for v in row)
    records = [observe(row, "strict") for row in rows]
    outcomes = {"strict": b"".join(records)}
    mismatches = {}
    for key in SITES:
        changed = [observe(row, key) for row in rows]
        differs = [i for i, record in enumerate(changed) if record != records[i]]
        if key == "equivalent":
            require(not differs, "equivalent copy changed")
        else:
            require(differs and all((records[i][0] != changed[i][0]) == (key in ("denied", "empty"))
                                    for i in differs), "ineffective lease copy control")
            mismatches[key] = [len(differs), differs[0]]
        outcomes[key] = b"".join(changed)
    successes = sum(record[0] for record in records)
    require(successes == 105 and len(set(outcomes.values())) == 7
            and all(len(out) == 15336 for out in outcomes.values())
            and max(map(len, (packet, data, *outcomes.values()))) <= native.MAX_PACKET,
            "changed copy observations")
    return packet, data, outcomes, dict(cases=len(rows), successes=successes, mismatches=mismatches)


def prepare(inputs, selection):
    crate = a4.read_crate(native.ROOT / "profiles/span_copy")
    require(set(crate) == {"copying.rs", "replay.rs"}, "changed span copy sources")
    require(selection["subject"] == replay.identity(inputs)
            and all(pair_program.project(inputs["views.rs"]).values()), "detached mutable spans")
    codes = programs(crate["copying.rs"])
    packet, data, answers, counts = corpus()
    units = {name: (native.ROOT / name).read_bytes() for name in
             ("lean/SpanCopy.lean", "lean/SpanCopyTests.lean", "tools/span_copy.py")}
    units.update(selection=canonical(selection), data=data, packet=packet, driver=crate["replay.rs"],
                 **{"views.rs": inputs["views.rs"]})
    for key, code in codes.items():
        units["code/" + key] = code
        units["output/" + key] = answers[key]
    scope = dict(subject=selection["subject"], selection=selection["projection"],
                 projection=replay.identity(units), **counts)
    return units, scope


def validate(observed):
    inputs = mutable_checks.sources(native.ROOT)
    selection = pair_program.prepare(inputs["views.rs"], replay.identity(inputs))[-1]
    require(canonical(observed.get(pair_program.PHASE)) == canonical(selection)
            and canonical(observed.get(PHASE)) == canonical(prepare(inputs, selection)[1]),
            "detached lease copy observations")


def exercise(inputs, selection, work, stage, build, execute, run):
    with phase(PHASE) as details:
        units, scope = prepare(inputs, selection)
        build("SpanCopy")
        module = stage("SpanCopyTests")
        (work / "copies.json").write_bytes(units["packet"])
        answer = units["output/strict"]
        require(execute(module, cwd=work, limit=len(answer)) == answer, "Lean copy disagreement")
        require((work / "copies.json").read_bytes() == units["packet"] and
                all((work / name).read_bytes() == units["lean/" + name] for name in (module, "SpanCopy.lean")),
                "changed copy proof inputs")
        for key in ("strict", *SITES):
            with TemporaryDirectory(dir=work) as directory:
                rust = Path(directory)
                files = {"views.rs": units["views.rs"], "copying.rs": units["code/" + key],
                         "positions.bin": units["data"]}
                for name, value in files.items():
                    (rust / name).write_bytes(value)
                lines = units["driver"].decode("ascii").split("\n")
                expected = units["output/" + key]
                debug, optimized = a1.rust_outputs(run, rust, lines, len(expected))
                require(debug == optimized == expected, f"wrong lease copy for {key}")
                if key == "strict":
                    run("rustc", "--edition=2024", "--target", native.HOST, "--test", rust / "__driver.rs",
                        "-o", rust / "tests", cwd=rust)
                    run(rust / "tests", cwd=rust)
                require((rust / "__driver.rs").read_bytes() == units["driver"] and
                        all((rust / name).read_bytes() == value for name, value in files.items()),
                        "changed copy comparison inputs")
        require(scope == prepare(mutable_checks.sources(native.ROOT), selection)[1], "changed copy subject")
        details.update(scope)
