"""B4. Link the cleanup caller to the B1 ownership program and the B3 cut model."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, fixed_buffer, native, owner_program, owned_buffer, partial_buffer as cuts, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "cleanup.correspondence"
GUARD = "f2cc1d5575786a1475fa46ffdb1ee5d3bfb78e323a7ec35260d27c5c65b17f1c"
BUFFER = b"    let mut buffer = Buffer::<_, N>::new();\n"
LOCAL = b"    let mut pending = None;\n"
NOTE = b"    // Declare the temporary after the buffer so it unwinds first.\n"
UNWIND = b"1 => resume_unwind(Box::new(cut)),"
# The two-column grammar leaves the client, payload and observer pinned.
# The alternative fuel comparison is equivalent on reachable iterations.
SITES = {
    "inclusive": (b"issued == fuel", b"issued >= fuel"),
    "fullRange": (b"if issued == total {", b"if issued == total || issued == i8::MAX as u8 {"),
    "localFirst": (BUFFER + NOTE + LOCAL, LOCAL + BUFFER),
    "stagePositive": (b"interrupted && !stage", b"interrupted && stage"),
    "keepStaged": (b"pending = Some(token);\n            break 2;", b"std::mem::forget(token);\n            break 2;"),
    "keepReturned": (b"pending = Some(returned);", b"std::mem::forget(returned);"),
    "unwindLocal": (UNWIND, b"1 => { std::mem::forget(pending); resume_unwind(Box::new(cut)) },"),
    "destroy": (b"drop(token);\n    }", b"std::mem::forget(token);\n    }"),
}


def project(source):
    """Recognize independent sites, then check every remaining byte."""
    fields = {}
    for key, (original, edited) in SITES.items():
        normal, other = source.count(original), source.count(edited)
        require(normal + other == 1, "ambiguous guard effect")
        fields[key] = bool(other if key == "inclusive" else normal)
        source = source.replace(edited, original)
    require(sha256(source).hexdigest() == GUARD, "unreviewed cleanup caller")
    return fields


def trials(source):
    require(sha256(source).hexdigest() == GUARD, "unreviewed cleanup baseline")
    yield "baseline", source
    for name, (original, edited) in SITES.items():
        yield name, source.replace(original, edited)


def cases():
    yield from cuts.cases()
    # The original small-capacity campaign cannot reach the last byte ID.
    # Include excess fuel, rejection of 255 and a cut on either side of it.
    for cap, total, fuel in ((0, 0, 255), (8, 3, 255), (254, 128, 127), (254, 255, 255),
                             (255, 255, 254), (255, 255, 255)):
        for stage in (False, True):
            for tag in (cuts.NORMAL, cuts.UNWIND, cuts.ABORT, cuts.UNKNOWN, 3):
                yield cuts.Cut(cap, total, fuel, stage, tag)


def predict(cut, name):
    """Alter only the affected partition or exit. Use arithmetic, not the loop."""
    if name == "fullRange" and cut.planned > 127 and min(cut.capacity, cut.attempts) >= 127:
        limited = replace(cut, planned=127).observe()
        return limited[:2] + bytes([cut.planned - 127]) + limited[3:]
    if name == "stagePositive":
        return replace(cut, stage=not cut.stage).observe()
    row = cut.observe()
    stop, pending, _, held = row[:4]
    lost = (name == "keepStaged" and stop == cuts.STAGED
            or name == "keepReturned" and stop == cuts.FULL)
    if lost:
        row = row[:1] + b"\0" + row[2:]
    if cut.exit not in (cuts.NORMAL, cuts.UNWIND, cuts.ABORT):
        return row
    if cut.exit == cuts.ABORT:
        if lost:
            return row[:6+held] + bytes([held]) + row[8+held:]
        return row
    start = 6 + held
    events = row[start:-1]
    if pending and name == "localFirst":
        events = events[1:] + events[:1]
    if pending and (lost or name == "unwindLocal" and cut.exit == cuts.UNWIND):
        events = events[1:]
    if name == "destroy":
        events = b""
    return row[:start-1] + bytes([len(events)]) + events + b"\0"


def owner_scope(source):
    fixture = owned_buffer.FIXTURE
    files = fixed_buffer.fixture_sources(fixture, ())
    require(files["owned.rs"] == source, "different cleanup buffer")
    subject = fixed_buffer.subject(fixed_buffer.fixture_inputs(fixture, native.ROOT), files)
    return owner_program.prepare(source, subject)[-1]


def prepare(files, subject):
    owner = files["owned.rs"]
    dependency = owner_scope(owner)
    program = owner_program.Parser(owner).extract()
    jobs = list(cases())
    data = b"".join(cut.request() for cut in jobs)
    original, expected = cuts.corpus()[:2]
    oracle = [cut.observe() for cut in jobs]
    require(len(set(jobs)) == len(jobs) == 1340 and data.startswith(original)
            and b"".join(oracle).startswith(expected), "changed interruption coverage")
    site = b"8 => run!(8),"
    driver = files["corpus.rs"]
    require(driver.count(site) == 1, "review guard capacities")
    driver = driver.replace(site, site + b" 254 => run!(254), 255 => run!(255),")
    variants = []
    programs, changes = [], {}
    reply = bytearray()
    for name, code in trials(files["guard.rs"]):
        programs.append(dict(owner=program, **project(code)))
        answers = [predict(cut, name) for cut in jobs]
        changed = sum(row != exp for row, exp in zip(answers, oracle, strict=True))
        accepted = name in ("baseline", "inclusive")
        require((changed == 0) == accepted, "ineffective guard control")
        changes[name] = changed
        transcript = b"".join(answers)
        variants.append((code, transcript))
        reply.append(accepted)
        reply.extend(transcript)
    require(len(set(code for code, _ in variants)) == len(programs)
            and len(set(t for _, t in variants)) == len(programs)-1, "duplicate guard trial")
    packet = canonical(programs)
    require(max(map(len, (data, reply, packet))) <= native.MAX_PACKET, "oversized guard campaign")
    units = {path: (native.ROOT / path).read_bytes() for path in
             ("lean/GuardProgram.lean", "tools/guard_program.py")}
    units.update(owner=canonical(dependency), driver=driver, data=data, packet=packet, reply=bytes(reply),
                 layouts=canonical([sha256(code).hexdigest() for code, _ in variants]))
    details = dict(subject=subject, owner=dependency["projection"], projection=replay.identity(units),
                   cases=len(jobs), changed=changes)
    return units, variants, details


def validate(observed):
    files = fixed_buffer.fixture_sources(cuts.FIXTURE, cuts.IMPORTS)
    subject = fixed_buffer.subject(fixed_buffer.fixture_inputs(cuts.FIXTURE, native.ROOT), files)
    scope = prepare(files, subject)[-1]
    original, answer = cuts.corpus()[:2]
    row = dict(subject=subject, corpus=sha256(original).hexdigest(),
               expected=sha256(answer).hexdigest(), **cuts.COUNTS)
    require(canonical(observed.get(PHASE)) == canonical(scope)
            and all(canonical(observed.get(key)) == canonical(row) for key in cuts.FIXTURE.phases())
            and canonical(observed.get(owner_program.PHASE)) == canonical(owner_scope(files["owned.rs"])),
            "stale cleanup correspondence")


def exercise(source, subject, work, stage, execute, run, check, answer):
    files = fixed_buffer.fixture_sources(cuts.FIXTURE, cuts.IMPORTS)
    require(source == files["guard.rs"] and answer == cuts.corpus()[1], "different cleanup campaign")
    units, variants, details = prepare(files, subject)
    with phase(PHASE, **details):
        module = stage("GuardProgram")
        staged = {module: units["lean/GuardProgram.lean"], "guards.json": units["packet"],
                  "guard-cuts.bin": units["data"]}
        for name, raw in staged.items():
            if name != module:
                (work / name).write_bytes(raw)
        output = execute(module, cwd=work, limit=len(units["reply"]))
        require(output == units["reply"], "Lean guard trial mismatch")
        with TemporaryDirectory(dir=work) as directory:
            rust = Path(directory)
            common = {"cuts.bin": units["data"], "owned.rs": files["owned.rs"]}
            for name, raw in common.items():
                (rust / name).write_bytes(raw)
            driver = units["driver"].decode("ascii").split("\n")
            observed = []
            for code, transcript in variants:
                (rust / "guard.rs").write_bytes(code)
                debug, optimized = a1.rust_outputs(run, rust, driver, len(transcript))
                require(debug == optimized == transcript, "Rust guard trial mismatch")
                expected = common | {"guard.rs": code, "__driver.rs": units["driver"]}
                require(all((rust / name).read_bytes() == raw for name, raw in expected.items()),
                        "changed guard trial inputs")
                observed.append(debug)
            from tools import cleanup_adequacy
            cleanup_adequacy.exercise(source, details, units, observed, common, rust, work, stage, execute, run)
        require(all((work / name).read_bytes() == raw for name, raw in staged.items())
                and prepare(files, subject)[-1] == details, "changed guard inputs")
