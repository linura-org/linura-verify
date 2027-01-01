"""A14. Recover complete nested reports with two independent byte consumers."""

from hashlib import sha256
from itertools import product
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, a4, field_sequence as scan, linked_scanner, native, replay, result_patterns, terminal_wire
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.reports"
STANDARD = (True,) * 5
NAMES = ("forward", "offsetLittle", "sizeLittle", "offsetChecked", "sizeChecked")
PROBES = ((0, 0, 0), (1, 255, 256), (255, 0x12345678, 0x4321),
          (2, 2**32-1, 65535), (8, 2**32, 1), (9, 1, 65536), (10, 2**32, 65536))
DRIVERS = ("lean/FieldWireKernel.lean", "lean/FieldWire.lean", "tools/field_wire.py")
# The payload identity assertion is retained in every edited Rust scanner.
VIEWS = b"""            let start = view.offset + 2;
            let end = start + view.payload.len();
            assert!(std::ptr::eq(view.payload, &case[start..end]));
"""


def field_bytes(flags, depth, offset, size):
    _, little, order, checked, narrow = flags
    head = terminal_wire.record((True, little, checked), (3, depth, offset))
    if head is None or narrow and size >= 65536:
        return None
    return head + list((size % 65536).to_bytes(2, "little" if order else "big"))


def body(flags):
    _, little, order, checked, narrow = flags

    def write(value, bits, le, check):
        expr = f"u{bits}::try_from({value}).unwrap()" if check else f"({value} as u{bits})"
        return f"            out.extend({expr}.to_{'le' if le else 'be'}_bytes());\n".encode("ascii")

    return (b"            out.extend([3, view.depth]);\n" + write("view.offset", 32, little, checked)
            + write("view.payload.len()", 16, order, narrow))


def loop(flags):
    order = b"" if flags[0] else b".into_iter().rev()"
    return b"for view in report.fields" + order + b" {\n" + VIEWS + body(flags) + b"        }"


def project(raw):
    """Recognize the complete loop, including visitation order and all three writes."""
    between = rb"for view in report\.fields(\.into_iter\(\)\.rev\(\))? \{\n" + re.escape(VIEWS)
    code = (rb"            out\.extend\(\[3, view\.depth\]\);\n"
            rb"            out\.extend\((u32::try_from\(view\.offset\)\.unwrap\(\)|\(view\.offset as u32\))"
            rb"\.to_(le|be)_bytes\(\)\);\n"
            rb"            out\.extend\((u16::try_from\(view\.payload\.len\(\)\)\.unwrap\(\)|"
            rb"\(view\.payload\.len\(\) as u16\))\.to_(le|be)_bytes\(\)\);\n        \}")
    match = re.fullmatch(between + code, raw)
    require(match is not None, "unsupported field loop")
    reverse, offset, endian, size, order = match.groups()
    return reverse is None, endian == b"le", order == b"le", offset.startswith(b"u32"), size.startswith(b"u16")


def variants(source):
    result_patterns.project(source)
    current = loop(STANDARD)
    require(source.count(current) == 1, "review field loop site")
    for flags in product((True, False), repeat=5):
        code = loop(flags)
        require(project(code) == flags, "field projection disagreement")
        yield flags, source.replace(current, code)


def boundary_driver():
    """Run the exact narrowings beyond the valid scanner domain, without a 4 GiB allocation."""
    lines = ["#![forbid(unsafe_code)]", "struct View<'a>{depth:u8,offset:usize,payload:&'a [u8]}"]
    layouts = [flags for flags in product((True, False), repeat=5) if flags[0]]
    for i, flags in enumerate(layouts):
        lines += [f"fn write{i}(view:View) -> Vec<u8> {{", "let mut out=Vec::new();",
                  body(flags).decode("ascii"), "out }"]
    lines += ["fn main(){", "std::panic::set_hook(Box::new(|_| {}));", "let data=vec![0u8;65536];"]
    for i, flags in enumerate(layouts):
        for d, o, n in PROBES:
            expected = field_bytes(flags, d, o, n)
            call = f"write{i}(View{{depth:{d},offset:{o},payload:&data[..{n}]}})"
            if expected is None:
                lines.append(f"assert!(std::panic::catch_unwind(||{call}).is_err());")
            else:
                lines.append(f"assert_eq!({call},{expected});")
    return lines + ['println!("field boundaries checked");', "}"]


def packets():
    """Syntactic framing alone cannot establish source offsets or the scanner's field order."""
    first = bytes.fromhex("03 01 04 03 02 01 ff fe")
    second = bytes.fromhex("03 00 04 00 00 00 00 00")
    fault = bytes.fromhex("02 01 06 00 00 00")
    complete = first + second + fault
    for i in range(len(complete)):
        yield complete[:i], None
    for raw in (complete + b"\0", fault + fault, first + b"\x04\x01" + bytes(4),
                b"\xff" + bytes(5), first + bytes((7, 0)) + bytes(4)):
        yield raw, None
    yield complete, ([[1, 0x01020304, 0xfeff], [0, 4, 0]], [2, 1, 6])
    yield bytes.fromhex("04 00 ff ff ff ff"), ([], [4, 0, 2**32 - 1])
    yield bytes.fromhex("00 ff 00 00 00 00"), ([], [0, 255, 0])
    yield second + bytes.fromhex("01 00 02 00 00 00"), ([[0, 4, 0]], [1, 0, 2])


def mutate(reports, records, flags):
    out = bytearray()
    count = 0
    for (fields, _), raw in zip(reports, records, strict=True):
        visits = fields if flags[0] else reversed(fields)
        edited = b"".join(bytes(field_bytes(flags, *f)) for f in visits) + raw[-6:]
        count += edited != raw
        out.extend(edited)
    return bytes(out), count


def prepare(files, terminal):
    receiver = a4.read_crate(native.ROOT / "profiles/field_wire")
    require(set(receiver) == {"receiver.rs", "packet.rs", "binding.rs", "borrow.rs"}, "unexpected report reader")
    source = receiver["receiver.rs"]
    variants_by_flags = dict(variants(files["repeated.rs"]))
    require(len(set(variants_by_flags.values())) == 32, "duplicate report layout")
    reports = [scan.logical(d, s) for d, s in scan.cases()]
    records = [scan.observe(d, s) for d, s in scan.cases()]
    transcript = b"".join(records)
    fields = sum(len(fs) for fs, _ in reports)
    require(len(transcript) == fields * 8 + 6 * len(reports) <= native.MAX_PACKET and
            len(records) == len(reports) == scan.COUNTS["cases"], "changed report coverage")
    raw, restored = zip(*packets())
    framed = b"".join(bytes([len(item)]) + item for item in raw)
    probes = [[field_bytes(flags, *row) for flags in variants_by_flags] for row in PROBES]
    trials = canonical(dict(layouts=[dict(zip(NAMES, flags, strict=True)) for flags in variants_by_flags],
                            probes=[(d, (o, n)) for d, o, n in PROBES], packets=list(map(list, raw)),
                            reports=len(reports)))
    lean = canonical([[flags == STANDARD for flags in variants_by_flags], probes, restored, reports])
    rust = canonical([restored, reports])
    require(max(map(len, (framed, trials, lean, rust))) <= native.MAX_PACKET, "oversized report campaign")
    controls = []
    for i in range(3):
        flags = tuple(index != i for index in range(5))
        edited, count = mutate(reports, records, flags)
        require(0 < count and len(edited) == len(transcript), "ineffective field control")
        controls.append((variants_by_flags[flags], edited, count))
    require(len({output for _, output, _ in controls}) == 3, "indistinct field controls")
    lines = boundary_driver()
    link = linked_scanner.prepare(files, terminal["subject"])[-1]
    units = {path: (native.ROOT / path).read_bytes() for path in DRIVERS}
    units.update(receiver=source, decoder=receiver["packet.rs"],
                 layouts=canonical([sha256(v).hexdigest() for v in variants_by_flags.values()]),
                 linked=canonical(link), terminal=canonical(terminal), trials=trials, transcript=transcript,
                 framed=framed, lean=lean, rust=rust, driver=canonical(lines))
    for i, (_, edited, _) in enumerate(controls):
        units[f"control/{i}"] = edited
    scope = dict(subject=terminal["subject"], linked=link["subject"], projection=replay.identity(units),
                 cases=len(reports), fields=fields, bytes=len(transcript), layouts=len(variants_by_flags),
                 probes=len(probes)*16, packets=len(raw), mismatches=[n for _, _, n in controls])
    return scope, units, controls, lines


def validate(observed):
    files, _, subject = scan.subject_inputs(native.ROOT)
    _, packet, decisions, _, details = result_patterns.prepare(files, subject)
    terminal = terminal_wire.prepare(files, details, packet, decisions)[-1]
    scope, units, _, _ = prepare(files, terminal)
    require(canonical(observed.get(PHASE)) == canonical(scope)
            and canonical(observed.get(terminal_wire.PHASE)) == canonical(terminal)
            and canonical(observed.get(linked_scanner.PHASE)) == units["linked"],
            "unbound scanner report")
    from tools import field_binding
    data = scan.corpus()[0]
    expected = field_binding.prepare(files, scope, data, units["transcript"])[0]
    require(canonical(observed.get(field_binding.PHASE)) == canonical(expected), "unbound scanner payloads")


def exercise(files, terminal, work, stage, build, execute, run, data, transcript):
    scope, units, controls, lines = prepare(files, terminal)
    with phase(PHASE, **scope):
        require(transcript == units["transcript"], "different report transcript")
        build("FieldWireKernel")
        module = stage("FieldWire")
        staged = {module: units["lean/FieldWire.lean"], "field-wire.json": units["trials"],
                  "field-wire.bin": transcript, "field-packets.bin": units["framed"]}
        for name, raw in staged.items():
            if name != module:
                (work / name).write_bytes(raw)
        require(execute(module, cwd=work, limit=len(units["lean"])) == units["lean"], "Lean report mismatch")
        with TemporaryDirectory(dir=work) as directory:
            rust = Path(directory)
            for name in ("field-wire.bin", "field-packets.bin"):
                (rust / name).write_bytes(staged[name])

            def check(driver, expected):
                debug, optimized = a1.rust_outputs(run, rust, driver, len(expected))
                require(debug == optimized == expected, "Rust report mismatch")
                require((rust / "__driver.rs").read_bytes() == "\n".join(driver).encode("ascii"),
                        "changed report driver")

            (rust / "packet.rs").write_bytes(units["decoder"])
            check(units["receiver"].decode("ascii").split("\n"), units["rust"])
            require(all((rust / name).read_bytes() == staged[name]
                        for name in ("field-wire.bin", "field-packets.bin")), "changed receiver input")
            require((rust / "packet.rs").read_bytes() == units["decoder"], "changed report decoder")
            check(lines, b"field boundaries checked\n")
            sources = {"sequences.bin": data, "field.rs": files["field.rs"], "sequence.rs": files["sequence.rs"]}
            for name, raw in sources.items():
                (rust / name).write_bytes(raw)
            for code, output, _ in controls:
                check(code.decode("ascii").split("\n"), output)
                require(all((rust / name).read_bytes() == raw for name, raw in sources.items()),
                        "changed field control inputs")
        require(all((work / name).read_bytes() == raw for name, raw in staged.items())
                and prepare(files, terminal)[0] == scope, "changed report inputs")
    from tools import field_binding
    field_binding.exercise(files, scope, data, transcript, work, stage, execute, run)
