"""A14. Join the decoded report to the scanner's current borrowed views."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, a4, field_sequence as scan, limited_binding, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.payloads"
APPROVED = "d3f08fd2810f7e32febfee718dd96f2fcd1cfd40a8bf3a4076fcae36caf3f5da"
GUARDS = {
    "count": b"observed.fields.len() == report.fields.len()",
    "depth": b"got.depth == view.depth",
    "offset": b"got.offset as usize == view.offset",
    "size": b"usize::from(got.size) == view.payload.len()",
    "terminal": b"observed.end == terminal(&report.end)?",
}


def project(source):
    """Recognize the complete reviewed caller and its five single omissions only."""
    if sha256(source).hexdigest() == APPROVED:
        return dict.fromkeys(GUARDS, True)
    require(source.count(b"true") == 1, "unsupported payload checker")
    matches = [key for key, guard in GUARDS.items()
               if sha256(source.replace(b"true", guard)).hexdigest() == APPROVED]
    require(len(matches) == 1, "unreviewed payload checker")
    return {key: key != matches[0] for key in GUARDS}


def programs(source):
    require(all(project(source).values()), "incomplete payload checker")
    result = [source]
    for key, guard in GUARDS.items():
        require(source.count(guard) == 1, "missing payload clause")
        changed = source.replace(guard, b"true")
        require(not project(changed)[key], "ineffective omission")
        result.append(changed)
    return result


def probes(record):
    """Expected weaker matches identify the one clause each packet violates."""
    yield record, "valid"
    yield record[:-1] + bytes([record[-1] ^ 1]), "terminal"
    tag = record[-6]
    yield record[:-6] + bytes([(tag + 1) % 3]) + record[-5:], "terminal"
    if tag != 4:
        yield record[:-5] + bytes([record[-5] ^ 1]) + record[-4:], "terminal"
    if len(record) > 6:
        yield record[:-14] + record[-6:], "count"
        for index, clause in ((1, "depth"), (2, "offset"), (6, "size")):
            yield record[:index] + bytes([record[index] ^ 1]) + record[index+1:], clause


def corpus():
    packed = bytearray()
    outputs = [bytearray() for _ in range(6)]
    lean = bytearray([1, 0, 0, 0, 0, 0])
    extra = dict.fromkeys(GUARDS, 0)
    cases = payload_bytes = attempts = 0
    transcript = bytearray()
    for depth, source in scan.cases():
        cases += 1
        fields, _ = scan.logical(depth, source)
        record = scan.observe(depth, source)
        transcript.extend(record)
        group = list(probes(record))
        require(len(set(raw for raw, _ in group)) == len(group), "duplicate report mutation")
        packed.append(len(group))
        for raw, clause in group:
            attempts += 1
            packed.extend(scan.frame(raw))
            if clause != "valid":
                extra[clause] += 1
            for key, stream in zip(("strict", *GUARDS), outputs, strict=True):
                decision = clause == "valid" or clause == key
                stream.append(decision)
                lean.append(decision)
            if clause == "valid":
                for _, offset, size in fields:
                    start = offset + 2
                    payload = source[start:start+size]
                    require(len(payload) == size, "payload outside case")
                    payload_bytes += size
                    framed = scan.frame(payload)
                    lean.extend(framed)
                    for stream in outputs:
                        stream.extend(framed)
    require(cases == 16153 and payload_bytes == 337246
            and extra == dict(count=2372, depth=2372, offset=2372, size=2372, terminal=48145),
            "changed payload coverage")
    require(max(map(len, (packed, lean, *outputs))) <= native.MAX_PACKET, "oversized payload campaign")
    counts = dict(cases=cases, payload_bytes=payload_bytes, attempts=attempts, false_matches=extra)
    return bytes(transcript), bytes(packed), bytes(lean), list(map(bytes, outputs)), counts


def crate_sources():
    crate = a4.read_crate(native.ROOT / "profiles/field_wire")
    require(crate.keys() == {"receiver.rs", "packet.rs", "binding.rs", "borrow.rs", "limited.rs", "within.rs"},
            "changed wire crate")
    return crate


def prepare(files, reports, data, transcript):
    crate = crate_sources()
    variants = programs(crate["binding.rs"])
    requested = canonical([project(code) for code in variants])
    original, packet, lean, outputs, counts = corpus()
    require(transcript == original and scan.corpus()[0] == data, "detached payload transcript")
    sources = {"packet.rs": crate["packet.rs"], "sequence.rs": files["sequence.rs"],
               "field.rs": files["field.rs"], "sequences.bin": data, "bindings.bin": packet}
    units = {path: (native.ROOT / path).read_bytes() for path in
             ("lean/FieldBinding.lean", "lean/FieldWireKernel.lean", "tools/field_binding.py")}
    units.update(sources, reports=canonical(reports), wire=original, driver=crate["borrow.rs"],
                 checks=requested, expected=lean)
    for index, (code, answer) in enumerate(zip(variants, outputs, strict=True)):
        units[f"checker-{index}"] = code
        units[f"answer-{index}"] = answer
    limited, budget = limited_binding.prepare(crate, sources, probes)
    require(not limited.keys() & units.keys(), "duplicate payload identity")
    units.update(limited)
    units["expected"] += limited["decisions"]
    require(len(units["expected"]) <= native.MAX_PACKET, "oversize bounded payload model")
    scope = dict(subject=reports["subject"], reports=reports["projection"], limited=budget,
                 projection=replay.identity(units), **counts)
    return scope, units, sources, variants, outputs


def exercise(files, reports, data, transcript, work, stage, execute, run):
    with phase(PHASE) as details:
        scope, units, sources, variants, outputs = prepare(files, reports, data, transcript)
        module = stage("FieldBinding")
        staged = {"bindings.bin": sources["bindings.bin"], "binding-checks.json": units["checks"]}
        for name, raw in staged.items():
            (work / name).write_bytes(raw)
        expected = units["expected"]
        require(execute(module, cwd=work, limit=len(expected)) == expected, "Lean payload disagreement")
        staged.update({"sequences.bin": data, module: units["lean/" + module],
                       "FieldWireKernel.lean": units["lean/FieldWireKernel.lean"]})
        for name in ("FrameLimit.lean", "SequenceFrames.lean"):
            staged[name] = units["lean/" + name]
        require(all((work / name).read_bytes() == raw for name, raw in staged.items()), "changed payload replay")
        with TemporaryDirectory(dir=work) as directory:
            rust = Path(directory)
            for name, raw in sources.items():
                (rust / name).write_bytes(raw)
            for i, (code, answer) in enumerate(zip(variants, outputs, strict=True)):
                (rust / "binding.rs").write_bytes(code)
                driver = units["driver"].decode("ascii").split("\n")
                debug, optimized = a1.rust_outputs(run, rust, driver, len(answer))
                require(debug == optimized == answer, "Rust payload disagreement")
                if i == 0:
                    run("rustc", "--edition=2024", "--target", native.HOST, "--test", rust / "__driver.rs",
                        "-o", rust / "tests", cwd=rust)
                    run(rust / "tests", cwd=rust)
                staged_rust = dict(sources, **{"binding.rs": code, "__driver.rs": units["driver"]})
                require(all((rust / name).read_bytes() == raw for name, raw in staged_rust.items()),
                        "changed payload checker inputs")
        limited_binding.exercise(scope, units, sources, work, run)
        require(prepare(files, reports, data, transcript)[0] == scope, "changed payload subject")
        details.update(scope)
    print("Current payload binding", scope, flush=True)
