"""Strict C5 source map for the reviewed atomic publication harness."""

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


PROFILE = "profiles/publication/handoff.rs"
FORMAT = "linura-verify.publication-source-map/v1"
MAX_SOURCE = 128 * 1024


def _require_once(source, needle):
    require(source.count(needle) == 1, f"missing or repeated publication obligation: {needle.decode()}")


def _body_end(source, start):
    opening = source.find(b"{", start)
    require(opening >= 0, "missing publication body")
    depth = 0
    quoted = False
    escaped = False
    i = opening
    while i < len(source):
        byte = source[i]
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte == 123:
            depth += 1
        elif byte == 125:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced publication body")


def map_source(path, source):
    require(type(path) is str and path == PROFILE, "unexpected publication source path")
    require(type(source) is bytes and 0 < len(source) <= MAX_SOURCE and source.isascii(),
            "invalid publication source")
    require(b"#![forbid(unsafe_code)]" in source, "publication source permits unsafe code")
    require(source.count(b"AtomicUsize::new(0)") == 3, "wrong publication counters")
    _require_once(source, b"counter.load(Ordering::Acquire)")
    _require_once(source, b"payload.store(((i + 1) << 8) | usize::from(item), Ordering::Relaxed)")
    _require_once(source, b"ready.store(i + 1, Ordering::Release)")
    _require_once(source, b"let word = payload.load(Ordering::Relaxed)")
    _require_once(source, b"free.store(i + 1, Ordering::Release)")
    require(source.count(b"wait(&free, i)") == 1 and source.count(b"wait(&ready, i + 1)") == 1,
            "missing publication handshake")
    require(b"Ordering::Relaxed" in source and b"Ordering::Acquire" in source
            and b"Ordering::Release" in source, "incomplete memory-order set")
    spans = {}
    for label, needle in (("wait", b"fn wait("), ("producer", b"scope.spawn(|| {"),
                           ("consumer", b"scope.spawn(|| {")):
        start = source.find(needle)
        require(start >= 0, f"missing {label} span")
        if label == "consumer":
            start = source.find(needle, start + 1)
        spans[label] = (start, _body_end(source, start))
    return {"format": FORMAT, "path": path, "source": sha256(source).hexdigest(),
            "orders": {"poll": "Acquire", "publish": "Release", "read": "Relaxed", "return": "Release"},
            "spans": {key: {"start": begin, "end": end,
                             "bytes": sha256(source[begin:end]).hexdigest()}
                      for key, (begin, end) in spans.items()},
            "obligations": ("single-writer-payload", "ready-release", "ready-acquire",
                            "relaxed-payload-read", "free-release", "free-acquire")}


def repository_map(root):
    root = Path(root).absolute()
    require(root.is_dir() and root.resolve() == root, "invalid repository root")
    path = root / PROFILE
    require(path.is_file() and not path.is_symlink(), "missing publication profile")
    return map_source(PROFILE, path.read_bytes())


def controls(source):
    mutations = (
        source.replace(b"counter.load(Ordering::Acquire)", b"counter.load(Ordering::Relaxed)", 1),
        source.replace(b"ready.store(i + 1, Ordering::Release)", b"ready.store(i + 1, Ordering::Relaxed)", 1),
        source.replace(b"free.store(i + 1, Ordering::Release)", b"free.store(i + 1, Ordering::Relaxed)", 1),
        source.replace(b"payload.load(Ordering::Relaxed)", b"payload.load(Ordering::Acquire)", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective source mutation")
    return mutations


def report(root):
    result = repository_map(root)
    return {"format": result["format"], "path": result["path"], "source": result["source"],
            "orders": result["orders"], "spans": result["spans"],
            "obligations": result["obligations"], "diagnostic_only": True}


if __name__ == "__main__":
    root = Path(sys.argv[1]).absolute() if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]
    print(json.dumps(report(root), sort_keys=True))

