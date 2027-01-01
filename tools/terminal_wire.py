"""A12. Bind projected match results to the exact terminal records consumed by callers."""

from hashlib import sha256
from itertools import product
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, field_sequence, native, replay, result_patterns
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.terminal"
LIMIT = 1 << 32
DISPATCH = b"let (tag, level, cursor) = terminal(report.end);\n        "
PROBES = ((4, 0, 0), (0, 255, 255), (1, 0, 256), (2, 17, 0x12345678), (4, 0, LIMIT-1), (2, 9, LIMIT))
PACKETS = ([], [0] * 5, [0] * 7, [3, 0, 0, 0, 0, 0], [4, 1, 0, 0, 0, 0],
           [255, 0, 0, 0, 0, 0], [4, 0, 1, 0, 0, 0], [1, 255, 255, 255, 255, 255])


def expression(tag_first, little, checked):
    pair = "tag, level" if tag_first else "level, tag"
    word = "u32::try_from(cursor).unwrap()" if checked else "(cursor as u32)"
    order = "le" if little else "be"
    return f"out.extend([{pair}]);\n        out.extend({word}.to_{order}_bytes());".encode("ascii")


def project(body):
    writer = re.fullmatch(
        rb"out\.extend\(\[(tag, level|level, tag)\]\);\n        out\.extend\("
        rb"(u32::try_from\(cursor\)\.unwrap\(\)|\(cursor as u32\))\.to_(le|be)_bytes\(\)\);", body)
    require(writer is not None, "unsupported terminal writer")
    pair, conversion, order = writer.groups()
    return dict(tagFirst=pair == b"tag, level", little=order == b"le",
                checked=conversion == b"u32::try_from(cursor).unwrap()")


def programs(source):
    # Keep the existing complete caller pin. Only these two statements vary in controls.
    result_patterns.project(source)
    current = DISPATCH + expression(True, True, True)
    require(source.count(current) == 1, "review terminal serialization")
    for flags in product((True, False), repeat=3):
        body = expression(*flags)
        yield flags, body, source.replace(current, DISPATCH + body)


def record(flags, probe):
    tag_first, little, checked = flags
    tag, level, cursor = probe
    if checked and cursor >= LIMIT:
        return None
    pair = [tag, level] if tag_first else [level, tag]
    return pair + list((cursor % LIMIT).to_bytes(4, "little" if little else "big"))


def boundary_driver(variants):
    # Exercise exact extracted statements at and beyond the four-byte limit.
    lines = ["#![forbid(unsafe_code)]"]
    for i, (_, body, _) in enumerate(variants):
        lines.extend([f"fn write{i}(tag:u8, level:u8, cursor:usize) -> Vec<u8> {{",
                      "let mut out = Vec::new();", body.decode("ascii"), "out }"])
    lines += ["fn main() {", "std::panic::set_hook(Box::new(|_| {}));"]
    for i, (flags, _, _) in enumerate(variants):
        for probe in PROBES:
            expected = record(flags, probe)
            call = f"write{i}{probe}"
            if expected is None:
                lines.append(f"assert!(std::panic::catch_unwind(|| {call}).is_err());")
            else:
                lines.append(f"assert_eq!({call}, {expected});")
    return lines + ['println!("terminal controls checked");', "}"]


def changed(records, flags):
    out = bytearray()
    count = 0
    for raw in records:
        tail = raw[-6:]
        other = bytes(record(flags, (*tail[:2], int.from_bytes(tail[2:], "little"))))
        out.extend(raw[:-6] + other)
        count += tail != other
    return bytes(out), count


def prepare(files, details, packet, decisions):
    variants = tuple(programs(files["repeated.rs"]))
    require(len({code for _, _, code in variants}) == 8, "duplicate terminal program")
    writers = [project(body) for _, body, _ in variants]
    cases = json.loads(packet)
    rows = json.loads(decisions)
    require(len(cases) == len(rows) == 270 and sum(rows) == 27, "incomplete terminal patterns")
    data = canonical(dict(programs=cases, writers=writers,
                          probes=[(tag, (depth, pos)) for tag, depth, pos in PROBES], packets=PACKETS))
    matrix = [[ok and all(flags) for flags, _, _ in variants] for ok in rows]
    encodings = [[record(flags, probe) for flags, _, _ in variants] for probe in PROBES]
    answers = canonical([matrix, [encodings, [False] * 6 + [True, True]]])
    require(max(len(data), len(answers)) <= native.MAX_PACKET, "oversized terminal campaign")
    records = [field_sequence.observe(depth, raw) for depth, raw in field_sequence.cases()]
    original = b"".join(records)
    require(len(records) == details["cases"] and sha256(original).hexdigest() == details["expected"],
            "unbound terminal observations")
    # Change one effect at a time on the complete native corpus. The coordinate
    # truncation control differs only outside this corpus, covered by PROBES.
    runs = []
    for index in (1, 2, 4):
        flags, _, code = variants[index]
        output, count = changed(records, flags)
        require((count == 0) == (index == 1), "ineffective terminal control")
        runs.append((code, output, count))
    require(len({output for _, output, _ in runs}) == 3, "indistinct terminal mutations")
    lines = boundary_driver(variants)
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/TerminalKernel.lean", "lean/TerminalWire.lean", "tools/terminal_wire.py")}
    inputs.update(patterns=canonical(details), trials=data, answers=answers, driver=canonical(lines),
                  programs=canonical([sha256(code).hexdigest() for _, _, code in variants]),
                  outputs=canonical([sha256(output).hexdigest() for _, output, _ in runs]))
    scope = dict(subject=details["subject"], patterns=details["projection"], projection=replay.identity(inputs),
                 decisions=len(cases)*len(variants), accepted=sum(map(sum, matrix)), probes=len(PROBES)*len(variants),
                 cases=len(records), mismatches=[count for _, _, count in runs])
    return data, answers, lines, runs, scope


def exercise(files, details, packet, decisions, work, stage, build, execute, run, data, transcript):
    submitted, expected, lines, runs, scope = prepare(files, details, packet, decisions)
    with phase(PHASE, **scope):
        require(sha256(data).hexdigest() == details["corpus"] and runs[0][1] == transcript,
                "changed terminal transcript")
        path = work / "terminal-wire.json"
        path.write_bytes(submitted)
        module = stage("TerminalWire")
        actual = execute(module, cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == submitted, "terminal replay disagreement")
        require(all((work / unit).read_bytes() == (native.ROOT / "lean" / unit).read_bytes()
                    for unit in (module, "TerminalKernel.lean")), "changed terminal proof")
        with TemporaryDirectory(dir=work) as directory:
            rust = Path(directory)
            debug, optimized = a1.rust_outputs(run, rust, lines, 128)
            require(debug == optimized == b"terminal controls checked\n", "terminal boundary mismatch")
            sources = {"sequences.bin": data, "field.rs": files["field.rs"], "sequence.rs": files["sequence.rs"]}
            for name, raw in sources.items():
                (rust / name).write_bytes(raw)
            for code, output, _ in runs:
                debug, optimized = a1.rust_outputs(run, rust, code.decode("ascii").split("\n"), len(output))
                require(debug == optimized == output, "terminal transcript disagreement")
                require((rust / "__driver.rs").read_bytes() == code and
                        all((rust / name).read_bytes() == raw for name, raw in sources.items()),
                        "changed terminal input")
        require(prepare(files, details, packet, decisions)[-1] == scope, "terminal subject changed")
    from tools import field_wire
    field_wire.exercise(files, scope, work, stage, build, execute, run, data, transcript)


def validate(observed):
    files, _, subject = field_sequence.subject_inputs(native.ROOT)
    _, packet, decisions, _, details = result_patterns.prepare(files, subject)
    expected = prepare(files, details, packet, decisions)[-1]
    require(canonical(observed.get(result_patterns.PHASE)) == canonical(details) and
            canonical(observed.get(PHASE)) == canonical(expected), "unbound terminal evidence")
