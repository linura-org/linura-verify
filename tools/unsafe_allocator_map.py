"""B8/D5 correspondence and transcript checks for the reviewed allocator meter."""

from hashlib import sha256
from pathlib import Path
import json
import re
import sys

try:
    from tools.repository import require
except ModuleNotFoundError:
    def require(condition, message):
        if not condition:
            raise ValueError(message)


PROFILE = "profiles/allocation/meter.rs"
FORMAT = "linura-verify.unsafe-allocator-map/v1"
FIELDS = ("alloc", "zeroed", "realloc", "free", "requested", "released")
MAX_SOURCE = 128 * 1024


def _once(source, needle):
    require(source.count(needle) == 1, f"missing or repeated allocator obligation: {needle.decode()}")


def _span(source, needle):
    start = source.find(needle)
    require(start >= 0, f"missing allocator method: {needle.decode()}")
    opening = source.find(b"{", start)
    require(opening >= start, "missing allocator method body")
    depth = 0
    for index in range(opening, len(source)):
        byte = source[index:index + 1]
        if byte == b"{":
            depth += 1
        elif byte == b"}":
            depth -= 1
            if depth == 0:
                return start, index + 1
    raise ValueError("unterminated allocator method")


def map_source(path, source):
    require(type(path) is str and path == PROFILE, "unexpected allocator source path")
    require(type(source) is bytes and 0 < len(source) <= MAX_SOURCE and source.isascii(),
            "invalid allocator source")
    require(b"unsafe impl GlobalAlloc for Meter" in source, "missing unsafe allocator implementation")
    for needle in (b"std::alloc::{GlobalAlloc, Layout, System}", b"Ordering::SeqCst",
                   b"static ALLOC", b"static ZEROED", b"static REALLOC", b"static FREE",
                   b"static REQUESTED", b"static RELEASED"):
        require(needle in source, f"missing allocator contract: {needle.decode()}")
    methods = {
        "alloc": _span(source, b"unsafe fn alloc("),
        "zeroed": _span(source, b"unsafe fn alloc_zeroed("),
        "realloc": _span(source, b"unsafe fn realloc("),
        "free": _span(source, b"unsafe fn dealloc("),
    }
    bodies = {key: source[start:end] for key, (start, end) in methods.items()}
    required = {
        "alloc": (b"ALLOC.fetch_add(1, Ordering::SeqCst)", b"REQUESTED.fetch_add(layout.size(), Ordering::SeqCst)", b"System.alloc(layout)"),
        "zeroed": (b"ZEROED.fetch_add(1, Ordering::SeqCst)", b"REQUESTED.fetch_add(layout.size(), Ordering::SeqCst)", b"System.alloc_zeroed(layout)"),
        "realloc": (b"REALLOC.fetch_add(1, Ordering::SeqCst)", b"REQUESTED.fetch_add(size, Ordering::SeqCst)", b"System.realloc(ptr, layout, size)", b"RELEASED.fetch_add(layout.size(), Ordering::SeqCst)", b"result"),
        "free": (b"FREE.fetch_add(1, Ordering::SeqCst)", b"RELEASED.fetch_add(layout.size(), Ordering::SeqCst)", b"System.dealloc(ptr, layout)"),
    }
    for key, needles in required.items():
        for needle in needles:
            require(needle in bodies[key], f"missing {key} forwarding: {needle.decode()}")
    _once(source, b"let before = snapshot();")
    _once(source, b"let after = snapshot();")
    _once(source, b"u8::try_from(after[i] - before[i]).unwrap()")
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
    path = root / PROFILE
    require(path.is_file() and not path.is_symlink(), "missing allocator profile")
    return map_source(PROFILE, path.read_bytes())


def controls(source):
    mutations = (
        source.replace(b"System.alloc(layout)", b"System.alloc_zeroed(layout)", 1),
        source.replace(b"Ordering::SeqCst", b"Ordering::Relaxed", 1),
        source.replace(b"RELEASED.fetch_add(layout.size(), Ordering::SeqCst);", b"", 1),
        source.replace(b"System.dealloc(ptr, layout)", b"System.alloc(layout)", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective allocator mutation")
    return mutations


def report(root):
    result = repository_map(root)
    return {"format": result["format"], "path": result["path"], "source": result["source"],
            "methods": result["methods"], "counters": result["counters"],
            "obligations": result["obligations"], "diagnostic_only": True}


if __name__ == "__main__":
    root = Path(sys.argv[1]).absolute() if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]
    print(json.dumps(report(root), sort_keys=True))
