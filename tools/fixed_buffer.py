"""Checked initialized-prefix model and separate Rust buffer observations."""

from hashlib import sha256
import json

from tools import a1, a4, native, replay, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

MODEL = ("SliceBounds", "LengthField", "FixedBuffer", "FixedBufferTests")
RUST = ("fixed.rs", "corpus.rs")
DRIVERS = ("tools/fixed_buffer.py", "tools/a1.py", "tools/a4.py", "tools/native.py")
COUNTS = dict(cases=1030, pushes=4939, rejected=2055, spare_mismatches=773, overwrite_mismatches=772)


def sources(folder):
    files = a4.read_crate(folder)
    require(set(files) == set(RUST), "unexpected buffer sources")
    return files


def cases():
    for capacity in (0, 1, 2, 7):
        for start in range(256):
            yield capacity, bytes((start + n * 13) % 256 for n in range(capacity + 2))
    yield 0, b""
    yield 1, b"*c"
    yield 7, b"\x02\x00*"
    for capacity in (31, 32, 257):
        yield capacity, bytes(i % 256 for i in range(capacity + 2))


def observe(capacity, data, *, expose=False, overwrite=False):
    """Use byte prefixes. The two faults each predict one complete mutant transcript."""
    output = bytearray()

    def record(prefix):
        size = len(prefix)
        output.extend(size.to_bytes(2, "little"))
        output.extend(prefix)
        for i in (max(0, size - 1), size, capacity, 65535):
            output.extend((i < (capacity if expose else size), prefix[i] if i < size else 0))

    record(b"")
    for n, value in enumerate(data):
        accepted = n < capacity
        output.extend((accepted, 0 if accepted else value))
        prefix = data[:min(n + 1, capacity)]
        if overwrite and not accepted and prefix:
            prefix = prefix[:-1] + bytes([value])
        record(prefix)
    return bytes(output)


def corpus():
    inputs, good, exposed, overwritten = (bytearray() for _ in range(4))
    counts = dict(cases=0, pushes=0, rejected=0, spare_mismatches=0, overwrite_mismatches=0)
    for capacity, data in cases():
        inputs.extend(capacity.to_bytes(2, "little") + len(data).to_bytes(2, "little") + data)
        answer = observe(capacity, data)
        spare = observe(capacity, data, expose=True)
        changed = observe(capacity, data, overwrite=True)
        good.extend(answer)
        exposed.extend(spare)
        overwritten.extend(changed)
        counts["cases"] += 1
        counts["pushes"] += len(data)
        counts["rejected"] += max(0, len(data) - capacity)
        counts["spare_mismatches"] += spare != answer
        counts["overwrite_mismatches"] += changed != answer
    require(counts == COUNTS, "incomplete buffer trials")
    require(max(map(len, (inputs, good, exposed, overwritten))) <= native.MAX_PACKET, "oversized buffer corpus")
    return bytes(inputs), bytes(good), bytes(exposed), bytes(overwritten), counts


def controls(source):
    for original, changed in (
        (b"self.as_slice().get(index)", b"self.bytes.get(index)"),
        (b"return Err(value);", b"if let Some(last) = self.bytes.last_mut() { *last = value; } return Err(value);"),
    ):
        require(source.count(original) == 1, "review the buffer control")
        yield source.replace(original, changed)


def validate(observed):
    phases = ("buffer.model", "buffer.rust", "buffer.controls")
    require(set(phases) <= observed.keys(), "missing buffer measurement")
    scope = observed[phases[0]]
    require(type(scope) is dict and set(scope) == {"subject", "corpus", "expected", *COUNTS}
            and all(type(scope[k]) is int and scope[k] == v for k, v in COUNTS.items())
            and all(trust.identity(scope[k]) for k in ("subject", "corpus", "expected"))
            and all(comparable(observed[name]) == comparable(scope) for name in phases[1:]),
            "inconsistent buffer measurements")


def exercise(compiler, root, work, run):
    folder = native.ROOT / "profiles/buffer"
    files = sources(folder)
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    inputs.update({path: (native.ROOT / path).read_bytes() for path in DRIVERS})
    context = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    data, answer, spare, changed, counts = corpus()
    scope = dict(subject=replay.identity(dict(inputs, **files, context=context)), corpus=sha256(data).hexdigest(),
                 expected=sha256(answer).hexdigest(), **counts)
    work.mkdir()
    path = work / "pushes.bin"
    path.write_bytes(data)
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    with phase("buffer.model", **scope):
        for module in MODEL[:-1]:
            build(module)
        actual = execute(stage(MODEL[-1]), cwd=work, limit=len(answer))
        require(actual == answer and path.read_bytes() == data, "buffer model disagrees with prefix specification")

    source = files["fixed.rs"]
    unit = work / "fixed.rs"

    def check(code, expected):
        unit.write_bytes(code)
        driver = files["corpus.rs"].decode("ascii").splitlines()
        debug, optimized = a1.rust_outputs(run, work, driver, len(expected))
        require(debug == optimized == expected, "buffer transcript mismatch")
        require(unit.read_bytes() == code and path.read_bytes() == data, "buffer inputs changed")

    with phase("buffer.rust", **scope):
        check(source, answer)
        tests = work / "tests"
        run("rustc", "--edition=2024", "--target", native.HOST, "--test", unit, "-o", tests, cwd=work)
        run(tests, cwd=work)
    with phase("buffer.controls", **scope):
        for code, expected in zip(controls(source), (spare, changed), strict=True):
            require(expected != answer, "ineffective buffer control")
            check(code, expected)

    require(sources(folder) == files and all((native.ROOT / name).read_bytes() == value
            for name, value in inputs.items()), "buffer checkout changed")
    print("Fixed buffer " + json.dumps(scope, sort_keys=True), flush=True)
