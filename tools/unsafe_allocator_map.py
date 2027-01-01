"""B8/D5 correspondence and transcript checks for the reviewed allocator meter."""

from hashlib import sha256
from pathlib import Path
import json
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import a4, fixed_buffer, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "allocation.meter"
PROOF = "lean/AllocationMeter.lean"
METER = "f6439546a8bd8a7d6403c4c92313196938f5824b8ce16cce228bfc38dec225f8"
TRIAL = "b85833b5b7a57ef5c1299d427596c4543a02f9678700dabafcb612623ea9a4a0"
WINDOWS = 37875
PROFILE = "profiles/allocation/meter.rs"
FORMAT = "linura-verify.unsafe-allocator-map/v1"
FIELDS = ("alloc", "zeroed", "realloc", "free", "requested", "released")
MAX_SOURCE = 128 * 1024


def _span(source, needle):
    # The reviewed template is pinned before any spans are interpreted.
    start = source.index(needle)
    return start, source.index(b"\n    }", start) + 6


def map_source(path, source):
    require(type(path) is str and path == PROFILE, "unexpected allocator source path")
    require(type(source) is bytes and 0 < len(source) <= MAX_SOURCE and source.isascii(),
            "invalid allocator source")
    require(sha256(source).hexdigest() == METER, "unreviewed allocator source")
    methods = {
        "alloc": _span(source, b"unsafe fn alloc("),
        "zeroed": _span(source, b"unsafe fn alloc_zeroed("),
        "realloc": _span(source, b"unsafe fn realloc("),
        "free": _span(source, b"unsafe fn dealloc("),
    }
    return {"format": FORMAT, "path": path, "source": sha256(source).hexdigest(),
            "methods": {key: {"start": start, "end": end, "bytes": sha256(source[start:end]).hexdigest()}
                        for key, (start, end) in methods.items()},
            "counters": FIELDS, "obligations": ("system-forwarding", "exact-layout", "seqcst-count",
                                                   "realloc-release-on-success", "byte-bounded-delta")}


def validate_window(events, expected):
    """Validate one six-counter D5 window without interpreting host effects."""
    require(type(events) is list and len(events) == len(FIELDS)
            and all(type(value) is int and 0 <= value <= 255 for value in events),
            "invalid allocator window")
    require(type(expected) is dict and set(expected) == set(FIELDS)
            and all(type(value) is int and 0 <= value <= 255 for value in expected.values()),
            "incomplete allocator expectation")
    for field, value in expected.items():
        require(events[FIELDS.index(field)] == value, f"allocator window mismatch: {field}")
    return True


def repository_map(root):
    root = Path(root).absolute()
    require(root.is_dir() and root.resolve() == root, "invalid repository root")
    files = a4.read_crate(root / "profiles/allocation")
    return checked_map(files)


def checked_map(files):
    require(set(files) == {"meter.rs", "trial.rs"} and sha256(files["trial.rs"]).hexdigest() == TRIAL,
            "unreviewed allocation trial")
    return map_source(PROFILE, files["meter.rs"])


def controls(source):
    mutations = (
        source.replace(b"System.alloc(layout)", b"System.alloc_zeroed(layout)", 1),
        source.replace(b"Ordering::SeqCst", b"Ordering::Relaxed", 1),
        source.replace(b"RELEASED.fetch_add(layout.size(), Ordering::SeqCst);", b"", 1),
        source.replace(b"System.dealloc(ptr, layout)", b"System.alloc(layout)", 1),
        source.replace(b"!result.is_null()", b"result.is_null()", 1),
        source.replace(b"        result\n", b"        ptr\n", 1),
        source.replace(b"System.realloc(ptr,", b"System.realloc(ptr.add(1),", 1),
        source.replace(b"ptr, layout, size)", b"ptr, layout, size + 1)", 1),
        source.replace(b"System.dealloc(ptr, layout)", b"System.dealloc(ptr, layout.pad_to_align())", 1),
        source.replace(b"&ALLOC, &ZEROED", b"&ZEROED, &ALLOC", 1),
        source.replace(b"counter.load(Ordering::SeqCst)", b"counter.load(Ordering::Relaxed)", 1),
        source.replace(b"let after", b"ALLOC.fetch_add(1, Ordering::SeqCst); let after", 1),
        source.replace(b"after[i] - before[i]", b"after[i] - after[i]", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective allocator mutation")
    return mutations


def catalogue():
    """Finite callback histories, with independent expected byte windows."""
    def pair(size, zeroed=False):
        return [{"request": dict(size=size, zeroed=zeroed)}, {"release": dict(size=size)}]

    def resize(success):
        return {"resize": dict(old=19, size=32, success=success)}

    calibration = pair(23) + [pair(19, True)[0], resize(True), pair(32)[1]]
    # The first six cover native windows. The remaining cases are model controls.
    return {
        "probe": (calibration, [1, 1, 1, 2, 74, 74]),
        "empty": ([], [0] * 6),
        "rejected": (pair(13), [1, 0, 0, 1, 13, 13]),
        "iterate": (pair(7), [1, 0, 0, 1, 7, 7]),
        "index": (pair(7) * 5, [5, 0, 0, 5, 35, 35]),
        "cleanup": (pair(17), [1, 0, 0, 1, 17, 17]),
        "failed": ([resize(False)], [0, 0, 1, 0, 32, 0]),
        "success": ([resize(True)], [0, 0, 1, 0, 32, 19]),
        "zeroed": (pair(19, True), [0, 1, 0, 1, 19, 19]),
        "maximum": (pair(255), [1, 0, 0, 1, 255, 255]),
        "too-wide": (pair(256), None),
        "wrap": (pair(1), None),
    }


def prepare(files, subject):
    rows = catalogue()
    packet = []
    for name, (calls, _) in rows.items():
        start = dict(zip(FIELDS, range(1, 7), strict=True))
        if name == "wrap":
            start["requested"] = 2 ** 64 - 1
        if name == "maximum":
            start["released"] = 2 ** 64 - 256
        packet.append([start, calls])
    data = canonical(packet)
    expected = canonical([result for _, result in rows.values()])
    inputs = {path: (native.ROOT / path).read_bytes() for path in (PROOF, "lean-toolchain", "tools/unsafe_allocator_map.py")}
    source = canonical(checked_map(files))
    scope = dict(subject=replay.identity(dict(inputs, source=source, labels=canonical(list(rows)))),
                 d5=subject, corpus=sha256(data).hexdigest(), expected=sha256(expected).hexdigest(),
                 histories=len(rows), windows=WINDOWS)
    return inputs[PROOF], data, expected, scope


def exercise(compiler, root, work, files, subject):
    proof, data, expected, scope = prepare(files, subject)
    with phase(PHASE, **scope):
        stage, _, _, execute = native.lean_tools(compiler, root / "lean", work)
        module = stage("AllocationMeter")
        packet = work / "meter.json"
        packet.write_bytes(data)
        require((work / module).read_bytes() == proof, "staged meter model changed")
        answer = execute(module, cwd=work, limit=len(expected))
        require(answer == expected, "allocation accounting disagrees with Lean")
        require((work / module).read_bytes() == proof and packet.read_bytes() == data
                and prepare(files, subject) == (proof, data, expected, scope), "meter inputs changed")
    print("Allocator meter " + json.dumps(scope, sort_keys=True), flush=True)
    return {name: dict(zip(FIELDS, values, strict=True))
            for name, values in zip(catalogue(), json.loads(answer), strict=True) if values is not None}


def verify_windows(raw, control, table):
    """Match the Lean deltas to each window in a real D5 transcript."""
    require(type(raw) is bytes and type(control) is bool, "invalid meter transcript")
    offset = count = 0

    def consume(label):
        nonlocal offset, count
        key = label if control or label == "probe" else "empty"
        validate_window(list(raw[offset:offset + 6]), table.get(key))
        offset += 6
        count += 1

    consume("probe")
    for capacity, data in fixed_buffer.cases():
        result = fixed_buffer.observe(capacity, data)
        for unwind in (0, 1):
            require(raw.startswith(result, offset), "unexpected functional trace")
            offset += len(result)
            consume("empty")
            for length in range(len(data) + 1):
                if length:
                    consume("rejected" if length > capacity else "empty")
                consume("iterate")
                consume("index")
            require(raw[offset:offset + 1] == bytes([unwind]), "unexpected cleanup mode")
            offset += 1
            consume("cleanup")
    require(count == WINDOWS and offset == len(raw), "incomplete allocation window coverage")


def report(root):
    result = repository_map(root)
    return {"format": result["format"], "path": result["path"], "source": result["source"],
            "methods": result["methods"], "counters": result["counters"],
            "obligations": result["obligations"], "diagnostic_only": True}


if __name__ == "__main__":
    root = Path(sys.argv[1]).absolute() if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]
    print(json.dumps(report(root), sort_keys=True))
