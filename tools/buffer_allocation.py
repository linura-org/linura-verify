"""Measure allocator callbacks in the fixed byte buffer's diagnostic process."""

from hashlib import sha256
import json

from tools import a1, a4, fixed_buffer, native, replay, trust
from tools import unsafe_allocator_map as meter
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

RUST = ("meter.rs", "trial.rs")
PHASES = ("allocation.buffer", "allocation.control")
COUNTS = dict(trials=2060, pushes=9878, rejected=4110, iterations=11938, reads=59690,
              unwinds=1030, control_allocations=77798, control_bytes=589846)


def sources(folder):
    files = a4.read_crate(folder)
    require(set(files) == set(RUST), "unexpected allocator harness")
    return files


def control(source):
    """Preserve every functional result while allocating on three distinct paths."""
    for original, size in ((b"return Err(value);", 13), (b"&self.bytes[..self.len]", 7)):
        require(source.count(original) == 1, "review the allocation control")
        probe = f"drop(std::hint::black_box(Box::new([42_u8; {size}]))); ".encode("ascii")
        source = source.replace(original, probe + original)
    return source + b"""
impl<const N: usize> Drop for Buffer<N> {
    fn drop(&mut self) {
        drop(std::hint::black_box(Box::new([42_u8; 17])));
    }
}
"""


def event(size=0, calls=1):
    """alloc, alloc_zeroed, realloc, dealloc, requested bytes, released bytes."""
    return bytes((calls, 0, 0, calls, calls * size, calls * size)) if size else bytes(6)


def corpus():
    inputs, _, _, _, _ = fixed_buffer.corpus()
    # Calibrate all four callbacks. A box takes 23 bytes and a zeroed
    # vector grows from 19 to 32 bytes before its final release.
    baseline = bytearray((1, 1, 1, 2, 74, 74))
    changed = baseline.copy()
    counts = dict.fromkeys(COUNTS, 0)
    for capacity, data in fixed_buffer.cases():
        result = fixed_buffer.observe(capacity, data)
        for unwind in (False, True):
            counts["trials"] += 1
            counts["unwinds"] += unwind
            counts["pushes"] += len(data)
            counts["rejected"] += max(0, len(data) - capacity)
            counts["iterations"] += 1 + len(data)
            counts["reads"] += 5 * (1 + len(data))
            # The first window is construction. Each push follows the preceding
            # iteration and five index probes. Cleanup has its own final window.
            log = bytearray(event())
            for length in range(len(data) + 1):
                if length:
                    log.extend(event(13 if length > capacity else 0))
                log.extend(event(7))
                log.extend(event(7, 5))
            cleanup = event(17)
            counts["control_allocations"] += sum(log[::6]) + cleanup[0]
            counts["control_bytes"] += sum(log[4::6]) + cleanup[4]
            baseline.extend(result + bytes(len(log)) + bytes([unwind]) + event())
            changed.extend(result + log + bytes([unwind]) + cleanup)
    require(counts == COUNTS, "incomplete allocation corpus")
    require(len(baseline) == len(changed) <= native.MAX_PACKET and baseline != changed,
            "ineffective allocation control")
    return inputs, bytes(baseline), bytes(changed)


def compare(actual, expected, label, level):
    require(len(actual) == len(expected), f"{label} opt={level} allocation transcript size")
    if actual != expected:
        first = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
        raise ValueError(f"{label} opt={level} allocation transcript byte {first} "
                         f"expected {expected[first]}, observed {actual[first]}")


def validate(observed):
    scope = observed.get(PHASES[0])
    digests = ("subject", "corpus", "expected", "control")
    require(type(scope) is dict and set(scope) == {*digests, *COUNTS}
            and all(trust.identity(scope[k]) for k in digests)
            and scope["expected"] != scope["control"]
            and all(type(scope[k]) is int and scope[k] == v for k, v in COUNTS.items())
            and comparable(scope) == comparable(observed.get(PHASES[1])),
            "inconsistent allocation measurements")


def prepare():
    profiles = native.ROOT / "profiles"
    files = sources(profiles / "allocation")
    buffer = fixed_buffer.sources(profiles / "buffer")
    inputs = {path: (native.ROOT / path).read_bytes()
              for path in (*fixed_buffer.DRIVERS, "tools/buffer_allocation.py", "tools/unsafe_allocator_map.py")}
    settings = canonical([native.HOST, native.rust_pin(), "2024", [0, 3], True, "unwind"])
    data, answer, changed = corpus()
    scope = dict(subject=replay.identity(dict(inputs, **buffer, **files, context=settings)),
                 corpus=sha256(data).hexdigest(), expected=sha256(answer).hexdigest(),
                 control=sha256(changed).hexdigest(), **COUNTS)
    return files, buffer, inputs, data, answer, changed, scope


def validate_meter(observed):
    files, *_, scope = prepare()
    expected = meter.prepare(files, scope["subject"])[-1]
    require(all(comparable(observed.get(name)) == comparable(scope) for name in PHASES)
            and comparable(observed.get(meter.PHASE)) == comparable(expected),
            "missing or stale allocation meter evidence")


def exercise(work, run, *, compiler, root):
    profiles = native.ROOT / "profiles"
    files, buffer, inputs, data, answer, changed, scope = prepare()
    work.mkdir()
    table = meter.exercise(compiler, root, work, files, scope["subject"])
    harness = files["trial.rs"].decode("ascii").splitlines()
    staged = {"pushes.bin": data, "meter.rs": files["meter.rs"]}
    for name, value in staged.items():
        (work / name).write_bytes(value)
    for label, code, expected in zip(PHASES, (buffer["fixed.rs"], control(buffer["fixed.rs"])),
                                     (answer, changed), strict=True):
        with phase(label, **scope):
            (work / "fixed.rs").write_bytes(code)
            debug, optimized = a1.rust_outputs(run, work, harness, len(expected))
            compare(debug, expected, label, 0)
            compare(optimized, expected, label, 3)
            for result in (debug, optimized):
                meter.verify_windows(result, label == "allocation.control", table)
            units = {**staged, "fixed.rs": code, "__driver.rs": "\n".join(harness).encode("ascii")}
            require(all((work / name).read_bytes() == value for name, value in units.items()),
                    "allocation inputs changed")
    require(files == sources(profiles / "allocation") and buffer == fixed_buffer.sources(profiles / "buffer")
            and all((native.ROOT / name).read_bytes() == value for name, value in inputs.items()),
            "allocation checkout changed")
    print("Buffer allocation " + json.dumps(scope, sort_keys=True), flush=True)
