"""Compare repeated and nested field parsing with an absolute-index oracle."""

from hashlib import sha256
from itertools import product
import json

from tools import a1, a4, native, replay, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

MODEL = ("SliceBounds", "LengthField", "FieldSequence", "FieldSequenceTests")
DRIVERS = ("tools/field_sequence.py", "tools/a1.py", "tools/a4.py", "tools/native.py")
PHASES = ("sequence.model", "sequence.rust", "sequence.controls")
COUNTS = dict(cases=16153, success=314, short_header=964, overflow=1347, short_payload=13528, reset=2062, ignored=1180)


def frame(payload):
    return len(payload).to_bytes(2, "little") + payload


def cases():
    for depth in range(4):
        for size in range(6):
            for raw in product((0, 1, 2, 254, 255), repeat=size):
                yield depth, bytes(raw)
    for x in range(256):
        body = frame(bytes((x,)))
        yield 1, frame(body + frame(b"")) + frame(body)
        yield 2, frame(frame(body + bytes((x,)))) + b"\xfe\xff"
    for fault in (b"\x01", b"\x01\x00", b"\xfd\xff", b"\xfe\xff", b"\xff\xff"):
        # A child error must precede the following sibling, even if a
        # missing byte could have been supplied by that sibling.
        yield 1, frame(b"") + frame(fault) + frame(b"")
        yield 2, frame(frame(frame(b"") + fault)) + b"\x00"
    last = frame(frame(b"x" * 65531))
    yield 1, last
    yield 1, last[:-1]
    yield 0, last + frame(b"") + b"\xff"
    yield 1, last + frame(b"\xfe\xff")
    yield 0, frame(b"") * 256
    nested = frame(b"abc")
    for _ in range(32):
        nested = frame(nested)
    yield 32, nested
    yield 33, nested


def logical(depth, data, *, reset=False, ignore=False):
    """Use mathematical offsets into a single array and explicit upper bounds."""
    fields = []

    def scan(level, pos, limit):
        while pos < limit:
            if pos + 2 > limit:
                return 0, level, pos
            size = data[pos] + 256 * data[pos + 1]
            end = pos + 2 + size
            if end - pos > 65535:
                return 1, level, pos
            if end > limit:
                return 2, level, pos
            fields.append((level, pos, size))
            if level:
                fault = scan(level - 1, pos + 2, end)
                if fault and not ignore:
                    return fault
            pos = end
        return None

    tag, level, pos = scan(depth, 0, len(data)) or (4, 0, len(data))
    return fields, (tag, level, 0 if reset and tag != 4 else pos)


def observe(depth, data, *, reset=False, ignore=False):
    """Serialize the independent oracle without consulting the candidate readers."""
    fields, (tag, level, pos) = logical(depth, data, reset=reset, ignore=ignore)
    records = bytearray()
    for remaining, offset, size in fields:
        records.extend((3, remaining))
        records.extend(offset.to_bytes(4, "little") + size.to_bytes(2, "little"))
    records.extend((tag, level))
    records.extend(pos.to_bytes(4, "little"))
    return bytes(records)


def corpus():
    inputs, good, reset, ignore = (bytearray() for _ in range(4))
    counts = dict(cases=0, success=0, short_header=0, overflow=0, short_payload=0, reset=0, ignored=0)
    for depth, data in cases():
        inputs.extend(bytes((depth,)) + len(data).to_bytes(4, "big") + data)
        result = observe(depth, data)
        wrong = observe(depth, data, reset=True)
        lost = observe(depth, data, ignore=True)
        good.extend(result)
        reset.extend(wrong)
        ignore.extend(lost)
        counts["cases"] += 1
        counts[{0: "short_header", 1: "overflow", 2: "short_payload", 4: "success"}[result[-6]]] += 1
        counts["reset"] += result != wrong
        counts["ignored"] += result != lost
    require(counts == COUNTS, "incomplete sequence corpus")
    require(max(map(len, (inputs, good, reset, ignore))) <= native.MAX_PACKET, "oversized sequence corpus")
    return bytes(inputs), bytes(good), bytes(reset), bytes(ignore)


def controls(source):
    for old, new in ((b"Failure {\n            offset: base,", b"Failure {\n            offset: 0,"),
                     (b"scan(field.payload, base + 2, depth - 1, fields)?;",
                      b"let _ = scan(field.payload, base + 2, depth - 1, fields);")):
        require(source.count(old) == 1, "review the nested parser controls")
        yield source.replace(old, new)


def validate(observed):
    require(set(PHASES) <= observed.keys(), "missing sequence measurements")
    scope = observed[PHASES[0]]
    require(type(scope) is dict and set(scope) == {"subject", "corpus", "expected", *COUNTS}
            and all(type(scope[k]) is int and scope[k] == v for k, v in COUNTS.items())
            and all(trust.identity(scope[k]) for k in ("subject", "corpus", "expected"))
            and all(comparable(observed[name]) == comparable(scope) for name in PHASES[1:]),
            "inconsistent sequence measurements")


def subject_inputs(root):
    folder = native.ROOT / "profiles/parser"
    files = a4.read_crate(folder)
    require(set(files) == {"field.rs", "sequence.rs", "corpus.rs", "repeated.rs"}, "unexpected parser sources")
    inputs = {f"lean/{m}.lean": (root / f"lean/{m}.lean").read_bytes() for m in MODEL}
    inputs.update({p: (native.ROOT / p).read_bytes() for p in DRIVERS})
    context = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return files, inputs, replay.identity(dict(inputs, **files, context=context))


def exercise(compiler, root, work, run, env):
    folder = native.ROOT / "profiles/parser"
    files, inputs, subject = subject_inputs(root)
    data, expected, reset, ignore = corpus()
    scope = dict(subject=subject, corpus=sha256(data).hexdigest(),
                 expected=sha256(expected).hexdigest(), **COUNTS)
    work.mkdir()
    path = work / "sequences.bin"
    path.write_bytes(data)
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    with phase("sequence.model", **scope):
        for module in MODEL[:-1]:
            build(module)
        actual = execute(stage(MODEL[-1]), cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == data, "sequence model mismatch")

    unit, field = work / "sequence.rs", work / "field.rs"
    field.write_bytes(files["field.rs"])
    source = files["sequence.rs"]
    driver = files["repeated.rs"].decode("ascii").splitlines()

    def check(code, answer):
        unit.write_bytes(code)
        debug, optimized = a1.rust_outputs(run, work, driver, len(answer))
        require(debug == optimized == answer, "sequence parser mismatch")
        require(path.read_bytes() == data and unit.read_bytes() == code and field.read_bytes() == files["field.rs"],
                "sequence inputs changed")
        return debug

    with phase("sequence.rust", **scope):
        original = check(source, expected)
        binary = work / "tests"
        run("rustc", "--edition=2024", "--target", native.HOST, "--test", work / "__driver.rs",
            "-o", binary, cwd=work)
        run(binary, cwd=work)
    from tools import sequence_program
    sequence_program.exercise(files, subject, work, stage, build, execute, run, check, expected)
    from tools import linked_scanner
    linked_scanner.exercise(files, subject, work, stage, build, execute, run, env)
    with phase("sequence.controls", **scope):
        compared = []
        for code, answer in zip(controls(source), (reset, ignore), strict=True):
            require(answer != expected, "ineffective sequence control")
            compared.append(check(code, answer))
    from tools import scan_adequacy
    scan_adequacy.exercise(source, scope, data, original, compared, check, work, stage, execute)
    from tools import result_patterns
    result_patterns.exercise(files, subject, work, stage, build, execute, run, data, expected)
    require(a4.read_crate(folder) == files and all((native.ROOT / p).read_bytes() == raw for p, raw in inputs.items()),
            "sequence checkout changed")
    print("Field sequences " + json.dumps(scope, sort_keys=True), flush=True)
