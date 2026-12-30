"""E1 model replay and a separate differential run of a reviewed Rust device."""

from hashlib import sha256
from pathlib import Path

from tools import a1, native, replay
from tools.benchmark import phase
from tools.repository import require

RUST = ("profiles/meter/device.rs", "profiles/meter/corpus.rs")
FUNCTIONS = tuple(f"crates/{native.PACKAGE}/src/{entry}.rs" for entry in ("credit", "remaining"))


def audit(rows):
    require(type(rows) is list and len(rows) == 2, "incomplete E1 evidence")
    for row, name in zip(rows, ("Replay.device", "Replay.noReset"), strict=True):
        require(type(row) is dict and set(row) == {"root", "axioms"} and row["root"] == name
                and replay.allowed_axioms(row["axioms"]), "unexpected E1 finding")


def prove(stage, build, checked, work, packet):
    # The M0 consumer has already reconciled its own inventory. Use its
    # producer-free environment and fresh outputs for the separate claims.
    with phase("e1.traces", packet=sha256(packet).hexdigest(), controls=2):
        build("Meter")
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


def exercise(root, work, run):
    native.copy_inputs(root, RUST)
    inputs = {path: (root / path).read_bytes() for path in (*RUST, *FUNCTIONS)}
    data = bytes(x for frame in frames() for x in frame)
    require(0 < len(data) <= native.MAX_PACKET, "unbounded meter corpus")
    expected = simulate(data)
    broken = simulate(data, reset=False)
    require(expected[:4] == b"\1\1\1\0" and broken[:4] == b"\1\1\1\1", "reset witness lost")
    with phase("e1.rust", frames=len(data) // 2, program=replay.identity(inputs),
               input=sha256(data).hexdigest(), expected=sha256(expected).hexdigest()):
        work.mkdir()
        (work / "frames.bin").write_bytes(data)
        for path in FUNCTIONS:
            (work / Path(path).name).write_bytes(inputs[path])
        unit, harness = (inputs[name] for name in RUST)
        rule = b"(0, 0) => 0,"
        require(unit.count(rule) == 1, "review the reset control")
        for code, result in ((unit, expected), (unit.replace(rule, b"(0, 0) => self.0,"), broken)):
            (work / "device.rs").write_bytes(code)
            debug, optimized = a1.rust_outputs(run, work, harness.decode("ascii").splitlines(), len(result))
            require(debug == optimized == result, "meter observation mismatch")
            require((work / "frames.bin").read_bytes() == data and (work / "device.rs").read_bytes() == code
                    and all((work / Path(p).name).read_bytes() == inputs[p] for p in FUNCTIONS),
                    "meter input changed")
        require(all((native.ROOT / name).read_bytes() == raw for name, raw in inputs.items()),
                "meter checkout changed")
