"""Bind the scoped reborrow model to the reviewed safe Rust implementation."""

from hashlib import sha256
from pathlib import Path

FORMAT = "linura-verify.reborrow-source-map/v1"
PROFILE = "profiles/borrow/views.rs"
MAX_SOURCE = 32 * 1024
METHODS = ("acquire", "subloan", "read", "release", "update")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _span(source, needle):
    start = source.find(needle)
    require(start >= 0, f"missing Rust method: {needle.decode()}")
    opening = source.find(b"{", start)
    require(opening >= start, "missing Rust method body")
    depth = 0
    for index in range(opening, len(source)):
        if source[index:index + 1] == b"{":
            depth += 1
        elif source[index:index + 1] == b"}":
            depth -= 1
            if depth == 0:
                return start, index + 1
    raise ValueError("unterminated Rust method")


def map_source(path, source):
    require(path == PROFILE and type(source) is bytes and 0 < len(source) <= MAX_SOURCE
            and source.isascii(), "invalid reborrow source")
    for needle in (b"#![forbid(unsafe_code)]", b"pub struct Loan<'a>(&'a [u8]);",
                   b"pub fn acquire(owner: &[u8], start: usize, count: usize)",
                   b"pub fn update(owner: &mut [u8], index: usize, value: u8)"):
        require(needle in source, f"missing reborrow contract: {needle.decode()}")
    needles = {
        "acquire": b"pub fn acquire(",
        "subloan": b"pub fn subloan(",
        "read": b"pub fn read(",
        "release": b"pub fn release(",
        "update": b"pub fn update(",
    }
    spans = {name: _span(source, needle) for name, needle in needles.items()}
    bodies = {name: source[start:end] for name, (start, end) in spans.items()}
    required = {
        "acquire": (b"start.checked_add(count)?", b"owner.get(start..end).map(Loan)"),
        "subloan": (b"acquire(self.0, start, count)"),
        "read": (b"self.0.get(index).copied()"),
        "release": (),
        "update": (b"owner.get_mut(index)", b"*slot = value", b"true", b"false"),
    }
    for name, needles in required.items():
        if isinstance(needles, bytes):
            needles = (needles,)
        for needle in needles:
            require(needle in bodies[name], f"missing {name} obligation: {needle.decode()}")
    return {"format": FORMAT, "path": path, "source": sha256(source).hexdigest(),
            "methods": {name: {"start": start, "end": end,
                                "sha256": sha256(source[start:end]).hexdigest()}
                        for name, (start, end) in spans.items()},
            "obligations": ("checked-parent-span", "relative-subloan", "borrowed-read",
                            "consuming-release", "exclusive-update")}


def controls(source):
    mutations = (
        source.replace(b"start.checked_add(count)?", b"start.wrapping_add(count)", 1),
        source.replace(b"owner.get(start..end).map(Loan)", b"owner.get_mut(start..end).map(|_| Loan(&[]))", 1),
        source.replace(b"self.0.get(index).copied()", b"self.0.get(0).copied()", 1),
        source.replace(b"*slot = value", b"*slot = 0", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective reborrow mutation")
    return mutations


def repository_map(root):
    root = Path(root).absolute()
    require(root.is_dir() and root.resolve() == root, "invalid repository root")
    path = root / PROFILE
    require(path.is_file() and not path.is_symlink(), "missing reborrow source")
    return map_source(PROFILE, path.read_bytes())
