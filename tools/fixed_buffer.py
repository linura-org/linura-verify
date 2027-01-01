"""Checked initialized-prefix model and separate Rust buffer observations."""

from dataclasses import dataclass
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


def sources(folder, names=RUST):
    files = a4.read_crate(folder)
    require(set(files) == set(names), "unexpected buffer sources")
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


@dataclass(frozen=True)
class Fixture:
    profile: str
    title: str
    model: tuple[str, ...]
    rust: tuple[str, str]
    drivers: tuple[str, ...]
    input_file: str

    def phases(self):
        return tuple(self.profile + "." + step for step in ("model", "rust", "controls"))


FIXTURE = Fixture("buffer", "Fixed buffer", MODEL, RUST, DRIVERS, "pushes.bin")


def validate(observed):
    validate_phases(observed, FIXTURE.phases(), COUNTS)


def validate_phases(observed, phases, counts):
    require(set(phases) <= observed.keys(), "missing buffer measurement")
    scope = observed[phases[0]]
    require(type(scope) is dict and set(scope) == {"subject", "corpus", "expected", *counts}
            and all(type(scope[k]) is int and scope[k] == v for k, v in counts.items())
            and all(trust.identity(scope[k]) for k in ("subject", "corpus", "expected"))
            and all(comparable(observed[name]) == comparable(scope) for name in phases[1:]),
            "inconsistent buffer measurements")


def exercise(compiler, root, work, run):
    run_fixture(compiler, root, work, run, FIXTURE, corpus(), controls)


def fixture_sources(fixture, imports):
    """Read each dependency through the complete inventory of its owning profile."""
    files = sources(native.ROOT / "profiles" / fixture.profile, fixture.rust)
    for profile, inventory, name in imports:
        require(name not in files and name in inventory, "invalid buffer dependency")
        files[name] = sources(native.ROOT / "profiles" / profile, inventory)[name]
    return files


def fixture_inputs(fixture, root):
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in fixture.model}
    inputs.update({path: (native.ROOT / path).read_bytes() for path in fixture.drivers})
    return inputs


def subject(inputs, files):
    context = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return replay.identity(dict(inputs, **files, context=context))


def run_fixture(compiler, root, work, run, fixture, trials, variants, *, imports=(), projection=None):
    """Run each model, reviewed implementation and pair of witnessed faults in a fresh directory."""
    model_phase, rust_phase, control_phase = fixture.phases()
    files = fixture_sources(fixture, imports)
    inputs = fixture_inputs(fixture, root)
    data, answer, first, second, counts = trials
    scope = dict(subject=subject(inputs, files), corpus=sha256(data).hexdigest(),
                 expected=sha256(answer).hexdigest(), **counts)
    work.mkdir()
    path = work / fixture.input_file
    path.write_bytes(data)
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    with phase(model_phase, **scope):
        for module in fixture.model[:-1]:
            build(module)
        actual = execute(stage(fixture.model[-1]), cwd=work, limit=len(answer))
        require(actual == answer and path.read_bytes() == data, "buffer model disagrees with specification")

    implementation, harness = fixture.rust
    for _, _, name in imports:
        with (work / name).open("xb") as stream:
            stream.write(files[name])
    source = files[implementation]
    unit = work / implementation

    def check(code, expected):
        unit.write_bytes(code)
        driver = files[harness].decode("ascii").splitlines()
        debug, optimized = a1.rust_outputs(run, work, driver, len(expected))
        require(debug == optimized == expected, "buffer transcript mismatch")
        require(unit.read_bytes() == code and path.read_bytes() == data, "buffer inputs changed")
        if fixture is FIXTURE:
            require((work / "__driver.rs").read_bytes() == "\n".join(driver).encode("ascii"),
                    "buffer driver changed")
        return debug

    with phase(rust_phase, **scope):
        original = check(source, answer)
        tests = work / "tests"
        run("rustc", "--edition=2024", "--target", native.HOST, "--test", unit, "-o", tests, cwd=work)
        run(tests, cwd=work)
    if fixture is FIXTURE:
        from tools import buffer_program
        buffer_program.exercise(source, scope["subject"], work, stage, build, execute, run, check, answer)
    if projection is not None:
        projection(source, scope["subject"], work, stage, execute, run, check, answer)
    transcripts = {}
    with phase(control_phase, **scope):
        for code, expected in zip(variants(source), (first, second), strict=True):
            require(expected != answer, "ineffective buffer control")
            transcripts[code] = check(code, expected)
    if fixture is FIXTURE:
        from tools import buffer_adequacy
        buffer_adequacy.exercise(source, scope["subject"], original, transcripts, check, work, stage, execute)

    require(all((work / name).read_bytes() == files[name] for _, _, name in imports),
            "buffer dependencies changed")
    require(fixture_sources(fixture, imports) == files and all((native.ROOT / name).read_bytes() == value
            for name, value in inputs.items()), "buffer checkout changed")
    print(fixture.title + " " + json.dumps(scope, sort_keys=True), flush=True)
