"""One reviewed slice parser. Model proofs and implementation tests have separate scopes."""

from hashlib import sha256
import json

from tools import a1, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

RUST = ("profiles/parser/field.rs", "profiles/parser/corpus.rs")
MODEL = ("lean/SliceBounds.lean", "lean/LengthField.lean", "lean/LengthFieldTests.lean")
FORMAT = "linura-verify.length-field/v1"
CASE_COUNT = 66075


def cases():
    yield b""
    for byte in range(256):
        yield bytes([byte])
    for n in range(65536):
        yield n.to_bytes(2, "little")
    for byte in range(256):
        yield bytes([1, 0, byte, 0, 0])
    yield b"\0\0trailing"
    for n in (1, 2, 3, 255, 256, 257, 4096, 65533):
        header = n.to_bytes(2, "little")
        payload = bytes((i * 13 + n) % 256 for i in range(n))
        yield header + payload
        if n > 1:
            yield header + payload[:-1]
        yield header + payload + b"\x01\x00\xff"
    for n in (65534, 65535):
        yield n.to_bytes(2, "little") + b"\xff" * n


def oracle(data):
    """Unbounded integer spec. Include both lengths so a moved split cannot disappear."""
    if len(data) < 2:
        return b"\0"
    size = int.from_bytes(data[:2], "little")
    end = 2 + size
    if end > 65535:
        return b"\1"
    if end > len(data):
        return b"\2"
    return b"\3" + end.to_bytes(2, "little") + size.to_bytes(2, "little") + data[2:end] + data[end:]


def corpus():
    inputs, expected, faulty = bytearray(), bytearray(), bytearray()
    counts = [0] * 4
    for data in cases():
        result = oracle(data)
        counts[result[0]] += 1
        inputs.extend(len(data).to_bytes(4, "big") + data)
        expected.extend(result)
        # Both overlong declarations wrap to an empty field in the faulty
        # decoder. All other results must remain byte-identical.
        faulty.extend(b"\3\2\0\0\0" + data[2:] if result == b"\1" else result)
    require(sum(counts) == CASE_COUNT and all(counts), "incomplete field corpus")
    require(max(len(inputs), len(expected), len(faulty)) <= native.MAX_PACKET, "oversized field corpus")
    return bytes(inputs), bytes(expected), bytes(faulty), counts


def controls(source):
    # Rebuild a second encoding of the same decoder, then a faulty one that
    # wraps before the range check. Neither variant supplies the oracle.
    original = b"u16::from_le_bytes(*header)"
    require(source.count(original) == 1, "review the field decoder controls")
    yield source.replace(original, b"u16::from(header[0]) | (u16::from(header[1]) << 8)")
    yield source.replace(original, original + b".wrapping_add(2).saturating_sub(2)")


def input_files(root):
    inputs = {name: (root / name).read_bytes() for name in (*MODEL, *RUST)}
    drivers = ("tools/length_field.py", "tools/a1.py", "tools/native.py")
    inputs.update({name: (native.ROOT / name).read_bytes() for name in drivers})
    inputs["context"] = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return inputs


def exercise(compiler, root, work, run):
    native.copy_inputs(root, RUST)
    inputs = input_files(root)
    data, expected, faulty, counts = corpus()
    scope = dict(subject=replay.identity(inputs), corpus=sha256(data).hexdigest(),
                 expected=sha256(expected).hexdigest(), cases=sum(counts))
    work.mkdir()
    path = work / "fields.bin"
    path.write_bytes(data)
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    with phase("parser.model", **scope):
        build("SliceBounds")
        build("LengthField")
        result = execute(stage("LengthFieldTests"), cwd=work, limit=len(expected))
        require(result == expected, "Lean field parser differs from the specification")

    source, driver = (inputs[name] for name in RUST)
    unit = work / "field.rs"
    unit.write_bytes(source)

    def check(code, answer):
        unit.write_bytes(code)
        debug, optimized = a1.rust_outputs(run, work, driver.decode("ascii").splitlines(), len(answer))
        require(debug == optimized == answer, "Rust field parser differs from expected observations")
        require(unit.read_bytes() == code and path.read_bytes() == data, "field inputs changed")

    with phase("parser.rust", **scope):
        binary = work / "tests"
        run("rustc", "--edition=2024", "--target", native.HOST, "--test", unit, "-o", binary, cwd=work)
        run(binary, cwd=work)
        check(source, expected)
    from tools import slice_source
    slice_source.exercise(source, scope["subject"], root, work, stage, build, execute, run, check, expected)
    from tools import field_demand
    field_demand.exercise(work, stage, build, execute, run)
    with phase("parser.controls", **scope):
        equivalent, broken = controls(source)
        check(equivalent, expected)
        require(faulty != expected, "missing field overflow counterexample")
        check(broken, faulty)

    from tools import spec_mutations
    spec_mutations.exercise(stage, build, execute, scope, work)

    require(inputs == input_files(native.ROOT) == input_files(root), "field inputs changed")
    print("Length field " + json.dumps(dict(format=FORMAT, **scope, short_header=counts[0],
          overflow=counts[1], short_payload=counts[2], fields=counts[3], mutant_mismatches=counts[1]),
          sort_keys=True), flush=True)
