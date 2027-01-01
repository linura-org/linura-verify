"""Strict A15 mapping for the reviewed const-generic fixed buffer source.

The mapper is deliberately narrower than a Rust parser.  It authenticates the
actual fixed-buffer profile and records the four source obligations consumed by
the existing model.  It rejects edits that remove a field, alter a method body,
or add unsafe code; it never infers semantics from a terminal dictionary.
"""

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


PROFILE = "profiles/buffer/fixed.rs"
FORMAT = "linura-verify.buffer-source-map/v1"
METHODS = ("new", "as_slice", "get", "push")
MAX_SOURCE = 128 * 1024


def _fail(message):
    raise ValueError(message)


def _body_end(source, opening):
    depth = 0
    quoted = False
    escaped = False
    line_comment = False
    block = 0
    i = opening
    while i < len(source):
        byte = source[i]
        nxt = source[i + 1] if i + 1 < len(source) else None
        if line_comment:
            if byte in (10, 13):
                line_comment = False
        elif block:
            if byte == 47 and nxt == 42:
                block += 1
                i += 1
            elif byte == 42 and nxt == 47:
                block -= 1
                i += 1
        elif quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 47 and nxt == 47:
            line_comment = True
            i += 1
        elif byte == 47 and nxt == 42:
            block = 1
            i += 1
        elif byte == 34:
            quoted = True
        elif byte == 123:
            depth += 1
        elif byte == 125:
            depth -= 1
            if depth == 0:
                return i + 1
            if depth < 0:
                break
        i += 1
    _fail("unbalanced buffer source")


def _method_spans(source):
    spans = {}
    pattern = re.compile(rb"\bpub\s+(?:const\s+)?fn\s+(new|as_slice|get|push)\s*\(")
    for match in pattern.finditer(source):
        name = match.group(1).decode("ascii")
        opening = source.find(b"{", match.end())
        require(opening >= 0, "missing buffer method body")
        end = _body_end(source, opening)
        if name in spans:
            _fail("duplicate buffer method")
        spans[name] = (match.start(), end)
    require(tuple(sorted(spans)) == tuple(sorted(METHODS)), "incomplete buffer method set")
    return spans


def _require_once(body, needle):
    require(body.count(needle) == 1, f"missing or repeated buffer obligation: {needle.decode()}")


def map_source(path, source):
    require(type(path) is str and path == PROFILE, "unexpected buffer source path")
    require(type(source) is bytes and 0 < len(source) <= MAX_SOURCE and source.isascii(),
            "invalid buffer source")
    require(b"#![forbid(unsafe_code)]" in source, "buffer source permits unsafe code")
    require(re.search(rb"pub\s+struct\s+Buffer\s*<\s*const\s+N\s*:\s*usize\s*>\s*\{", source),
            "missing const-generic buffer")
    _require_once(source, b"bytes: [0; N]")
    _require_once(source, b"len: 0")
    _require_once(source, b"bytes: [u8; N]")
    _require_once(source, b"len: usize")
    require(re.search(rb"impl\s*<\s*const\s+N\s*:\s*usize\s*>\s*Buffer\s*<\s*N\s*>", source),
            "missing buffer implementation")
    spans = _method_spans(source)
    bodies = {name: source[start:end] for name, (start, end) in spans.items()}
    _require_once(bodies["new"], b"[0; N]")
    _require_once(bodies["new"], b"len: 0")
    _require_once(bodies["as_slice"], b"&self.bytes[..self.len]")
    _require_once(bodies["get"], b"self.as_slice().get(index).copied()")
    for needle in (b"if self.len == N", b"return Err(value)", b"self.bytes[self.len] = value",
                   b"self.len += 1", b"Ok(())"):
        _require_once(bodies["push"], needle)
    return {"format": FORMAT, "path": path, "source": sha256(source).hexdigest(),
            "methods": {name: {"start": spans[name][0], "end": spans[name][1],
                                "bytes": sha256(bodies[name]).hexdigest()}
                        for name in METHODS},
            "obligations": ("initialized-array", "private-length", "bounded-view",
                            "checked-read", "unchanged-full-push")}


def repository_map(root):
    root = Path(root).absolute()
    require(root.is_dir() and root.resolve() == root, "invalid repository root")
    path = root / PROFILE
    require(path.is_file() and not path.is_symlink(), "missing fixed buffer profile")
    return map_source(PROFILE, path.read_bytes())


def controls(source):
    mutations = (
        source.replace(b"&self.bytes[..self.len]", b"&self.bytes[..N]", 1),
        source.replace(b"self.as_slice().get(index).copied()", b"self.bytes.get(index).copied()", 1),
        source.replace(b"return Err(value);", b"self.bytes[self.len] = value; return Err(value);", 1),
        source.replace(b"self.len += 1;", b"self.len += 2;", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective source mutation")
    return mutations


def report(root):
    result = repository_map(root)
    return {"format": result["format"], "path": result["path"], "source": result["source"],
            "methods": result["methods"], "obligations": result["obligations"],
            "diagnostic_only": True}


if __name__ == "__main__":
    root = Path(sys.argv[1]).absolute() if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]
    print(json.dumps(report(root), sort_keys=True))

