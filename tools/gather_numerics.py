"""G2. Compare two byte additions on the completed G1 neighbour gather."""

from collections import Counter
import struct

from tools import a1, a4, evidence, native, replay, workgroup
from tools.benchmark import phase
from tools.repository import require

MODEL = ("M0", "Workgroup", "GatherNumerics", "GatherNumericsTests")
PHASES = ("g2.model", "g2.cpu")
FAULTS = ("ok", "launch", "budget", "lane", "duplicate", "barrier", "incomplete", "byte")
SCALARS = 256 * 256
RUST = "profiles/gather/stencil.rs"


def mix(x, right):
    """Use a wide total and the inverse bound for doubling."""
    require(type(x) is int and type(right) is int and 0 <= x < 256 and 0 <= right < 256, "G2 operands")
    total = 2*x + right
    if x > 127:
        return bytes((1, 0, total & 255))
    if total > 255:
        return bytes((2, 0, total & 255))
    return bytes((0, total, total))


def answer(k, events):
    result, peers = workgroup.reference(k, events)
    if k["pad"] > 255 or any(x > 255 for x in k["input"]):
        return "byte", bytes([FAULTS.index("byte")])
    if result != "ok":
        return result, bytes([FAULTS.index(result)])
    data = k["input"]
    rows = [mix(x, peers[i]) for i, x in enumerate(data)]
    fits = all(row[0] == 0 for row in rows)
    spare = b"\x03\0\0" * (len(peers) - len(data))
    return result, bytes([0, fits]) + b"".join(rows) + spare


def trials():
    for name, k, events in workgroup.examples():
        yield name, dict(k, pad=min(k["pad"], 255)), events
    for name, k in (("bad-input", workgroup.launch([256], 1, pad=0)),
                    ("bad-pad", workgroup.launch([0], 1, pad=256))):
        yield name, k, workgroup.schedule(k)
    for x, y in ((0, 0), (0, 255), (127, 1), (127, 2), (128, 0), (255, 255), (85, 85), (86, 86)):
        for full in (False, True):
            k = workgroup.launch([x, y] if full else [x], 2, pad=y, spare=1)
            yield f"boundary-{x}-{y}-{full}", k, workgroup.schedule(k)
    values = (0, 1, 2, 63, 64, 126, 127, 128, 129, 254, 255)
    for width in range(1, workgroup.SLOT_LIMIT+1):
        for size in (0, *range(width+1, 2*width+1)):
            data = [values[(i+width) % len(values)] for i in range(size)]
            k = workgroup.launch(data, width, pad=255, spare=2)
            for mixed in (False, True):
                yield f"tile-{width}-{size}-{mixed}", k, workgroup.schedule(k, interleaved=mixed)
    k = workgroup.launch(list(range(256)), 16, pad=0)
    yield "grid-limit", k, workgroup.schedule(k, interleaved=True)


def corpus():
    scalar = b"".join(mix(x, y) for x in range(256) for y in range(256))
    cases, tiles = [], bytearray()
    lean, rust = bytearray(scalar), bytearray(scalar)
    counts = Counter()
    for _, k, events in trials():
        cases.append(dict(launch=k, events=events))
        result, record = answer(k, events)
        lean.extend(record)
        counts[result] += 1
        if result == "ok":
            counts["fit" if record[1] else "overflow"] += 1
            header = struct.pack("<HHBB", len(k["input"]), k["capacity"], k["width"], k["pad"])
            tiles.extend(header + bytes(k["input"]))
            rust.extend(record)
    data = dict(schedules=evidence.canonical(cases), tiles=bytes(tiles), lean=bytes(lean), rust=bytes(rust))
    require(counts == dict(ok=323, fit=43, overflow=280, barrier=4, incomplete=2, duplicate=2,
                           lane=2, budget=1, launch=11, byte=2), "incomplete G2 schedules")
    require(max(map(len, data.values())) <= native.MAX_PACKET, "oversized G2 batch")
    return data, dict(counts)


def sources(root):
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    for path in ("tools/gather_numerics.py", "tools/workgroup.py", "tools/a1.py", "tools/a4.py", "tools/native.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    files = a4.read_crate(native.ROOT / "profiles/gather")
    require(set(files) == {"stencil.rs"}, "changed G2 Rust inventory")
    inputs[RUST] = files["stencil.rs"]
    inputs["context"] = evidence.canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return inputs


def measurement(inputs, data, counts):
    return dict(subject=replay.identity(inputs), batch=replay.identity(data), results=counts, pairs=SCALARS)


def validate(observed):
    expected = evidence.canonical(measurement(sources(native.ROOT), *corpus()))
    require(all(evidence.canonical(observed.get(name)) == expected for name in PHASES),
            "incomplete G2 observations")


def compare(expected, actual):
    require(type(actual) is bytes and len(actual) == len(expected), "wrong G2 transcript size")
    if actual != expected:
        i = next(i for i, (x, y) in enumerate(zip(expected, actual)) if x != y)
        if i < 3*SCALARS:
            raise ValueError(f"G2 scalar disagreement at {divmod(i//3, 256)}")
        raise ValueError(f"G2 launch disagreement at byte {i - 3*SCALARS}")


def mutations(source):
    """Fixed, independently effective faults in the caller, outside mix."""
    for name, old, new in (("rotate", b"index - local", b"0"),
                           ("padding", b"unwrap_or(pad)", b"unwrap_or(0)"),
                           ("flag", b"out[flag] = 0", b"out[flag] = 1"),
                           ("spare", b"[3, 0, 0]", b"[0, 0, 0]")):
        require(source.count(old) == 1, "ambiguous G2 caller control")
        yield name, source.replace(old, new)


def caller_controls(run, work, source, data):
    expected = data["rust"]
    start = 3 * SCALARS
    for name, changed in mutations(source):
        path = work / name
        path.mkdir()
        (path / "tiles.bin").write_bytes(data["tiles"])
        lines = changed.decode("ascii").split("\n")
        slow, fast = a1.rust_outputs(run, path, lines, len(expected))
        require(slow == fast and len(slow) == len(expected) and slow[:start] == expected[:start]
                and slow[start:] != expected[start:] and (path / "tiles.bin").read_bytes() == data["tiles"]
                and (path / "__driver.rs").read_bytes() == changed, f"ineffective G2 caller control: {name}")


def exercise(compiler, root, work, run):
    work.mkdir()
    inputs = sources(root)
    data, counts = corpus()
    scope = measurement(inputs, data, counts)
    with phase(PHASES[0], **scope):
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        for module in MODEL[:-1]:
            build(module)
        path = work / "stencils.json"
        path.write_bytes(data["schedules"])
        expected = data["lean"]
        compare(expected, execute(stage(MODEL[-1]), cwd=work, limit=len(expected)))
        require(path.read_bytes() == data["schedules"]
                and all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"] for m in MODEL),
                "changed G2 model inputs")
    with phase(PHASES[1], **scope):
        path = work / "tiles.bin"
        path.write_bytes(data["tiles"])
        expected = data["rust"]
        lines = inputs[RUST].decode("ascii").split("\n")
        slow, fast = a1.rust_outputs(run, work, lines, len(expected))
        compare(expected, slow)
        compare(expected, fast)
        caller_controls(run, work, inputs[RUST], data)
        require(path.read_bytes() == data["tiles"] and (work / "__driver.rs").read_bytes() == inputs[RUST],
                "changed G2 Rust inputs")
    require(inputs == sources(native.ROOT), "changed G2 inputs")
    print(f"G2 checked {SCALARS} byte pairs, {counts['ok']} CPU launches and all schedule controls.", flush=True)
