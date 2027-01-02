"""E1 model replay and a separate differential run of a reviewed Rust device."""

from hashlib import sha256
from pathlib import Path

from tools import a1, native, replay, storage
from tools.benchmark import phase
from tools.repository import require

DEVICE = "profiles/meter/device.rs"
RUST = (DEVICE, "profiles/meter/corpus.rs")
FUNCTIONS = tuple(f"crates/{native.PACKAGE}/src/{entry}.rs" for entry in ("credit", "remaining"))
ROOTS = ("Replay.device", "Replay.noReset", "Replay.stream", "Replay.lostTag", "Replay.splitFrame")


def audit(rows):
    require(type(rows) is list and len(rows) == len(ROOTS), "incomplete E1 evidence")
    for row, name in zip(rows, ROOTS, strict=True):
        require(type(row) is dict and set(row) == {"root", "axioms"} and row["root"] == name
                and replay.allowed_axioms(row["axioms"]), "unexpected E1 finding")


def prove(stage, build, checked, work, packet):
    # The M0 consumer has already reconciled its own inventory. Use its
    # producer-free environment and fresh outputs for the separate claims.
    with phase("e1.traces", packet=sha256(packet).hexdigest(), controls=3, roots=list(ROOTS)):
        build("Meter")
        build("MeterStream")
        stage("MeterReplay")
        checked("MeterReplay")
        audit(replay.read_inventory(work))


def frames():
    # A short trace distinguishes missing reset, ignored errors and deduplication.
    yield from ((1, 1), (0, 0), (3, 0), (1, 200), (1, 200), (2, 1),
                (0, 1), (3, 42), (3, 0), (255, 0), (2, 255), (0, 0), (0, 0))
    for value in range(256):
        # All tags, plus valid and malformed reset and read frames.
        yield from ((0, 0), (1, 9), (0, value), (3, value), (value, 1))
        for amount in range(256):
            for op in (1, 2):
                yield from ((0, 0), (1, value), (op, amount))


def simulate(data, *, reset=True):
    require(len(data) % 2 == 0, "incomplete meter frame")
    state = 0
    replies = bytearray()
    for i in range(0, len(data), 2):
        tag, value = data[i:i + 2]
        valid = tag in (1, 2) or (tag in (0, 3) and value == 0)
        if tag == 1:
            state = min(255, state + value)
        elif tag == 2:
            state = max(0, state - value)
        elif tag == 0 and valid and reset:
            state = 0
        replies.extend((valid, state))
    return bytes(replies)


def rust_inputs(root, files):
    """Snapshot each job's Rust profile in memory. The shared stage is read-only here."""
    names = (*files, *FUNCTIONS)
    require(DEVICE in files and len({Path(p).name for p in names}) == len(names),
            "missing or overlapping meter inputs")
    inputs = {}
    for name in names:
        # Use the same staged arithmetic as the workspace build. Profile
        # files enter only this job's private compiler directory, never root.
        base = root if name in FUNCTIONS else native.ROOT
        raw = storage.read_regular(base / name, native.MAX_PACKET, "meter source")
        require(0 < len(raw) <= native.MAX_PACKET, "invalid meter source size")
        inputs[name] = raw
    require(all(storage.read_regular(native.ROOT / name, len(inputs[name]), "meter helper") == inputs[name]
                for name in FUNCTIONS), "staged meter helper changed")
    return inputs


def device_id(inputs):
    return replay.identity({path: inputs[path] for path in (DEVICE, *FUNCTIONS)})


def compare_rust(root, work, run, inputs, source, harness, corpus, data, expected, broken, rule, replacement):
    """Run one reviewed source mutation and the original under both optimization levels."""
    unit = inputs[source]
    require(unit.count(rule) == 1 and broken != expected, "ineffective meter control")
    compare_variants(root, work, run, inputs, source, harness, corpus, data, expected,
                     [(unit.replace(rule, replacement), broken)])


def compare_variants(root, work, run, inputs, source, harness, corpus, data, expected, controls):
    """Compile the baseline once and check every distinct substitution on the same input."""
    programs = [(inputs[source], expected), *controls]
    require(controls and all(0 < len(code) <= native.MAX_PACKET and 0 < len(answer) <= native.MAX_PACKET
                             for code, answer in programs)
            and len({code for code, _ in programs}) == len({row for _, row in programs}) == len(programs),
            "ineffective meter variants")
    work.mkdir()
    (work / corpus).write_bytes(data)
    dependencies = {Path(path).name: raw for path, raw in inputs.items() if path not in (source, harness)}
    for name, raw in dependencies.items():
        (work / name).write_bytes(raw)
    driver = inputs[harness].decode("ascii").splitlines()
    compiled_driver = "\n".join(driver).encode("ascii")
    profiles = tuple(name for name in inputs if name not in FUNCTIONS)
    for code, result in programs:
        module = work / Path(source).name
        module.write_bytes(code)
        debug, optimized = a1.rust_outputs(run, work, driver, len(result))
        require(debug == optimized == result, "meter observation mismatch")
        staged = dependencies | {corpus: data, module.name: code, "__driver.rs": compiled_driver}
        require(all(storage.read_regular(work / name, len(raw), "meter input") == raw
                    for name, raw in staged.items()), "meter input changed")
        require(rust_inputs(root, profiles) == inputs, "meter checkout changed")


def exercise(root, work, run):
    inputs = rust_inputs(root, RUST)
    data = bytes(x for frame in frames() for x in frame)
    require(0 < len(data) <= native.MAX_PACKET, "unbounded meter corpus")
    expected = simulate(data)
    broken = simulate(data, reset=False)
    require(expected[:4] == b"\1\1\1\0" and broken[:4] == b"\1\1\1\1", "reset witness lost")
    with phase("e1.rust", frames=len(data) // 2, program=replay.identity(inputs), device=device_id(inputs),
               input=sha256(data).hexdigest(), expected=sha256(expected).hexdigest()):
        compare_rust(root, work, run, inputs, *RUST, "frames.bin", data, expected, broken,
                     b"(0, 0) => 0,", b"(0, 0) => self.0,")
