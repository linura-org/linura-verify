"""Checked source correspondence for the A10 mutable-lease fixture.

The model and Rust driver are separate artifacts. This mapper binds the
reviewed Rust operations and branch guards to the source used by the
mutable-lease replay; it never compiles or executes the source.
"""

from __future__ import annotations

import hashlib
from pathlib import PurePosixPath
from typing import Any

FORMAT = "linura-verify.mutable-source-map/v1"
SOURCE = "profiles/mutable/views.rs"

_NEEDLES = (
    ("lease_type", "pub struct Lease<'a>(Option<&'a mut [u8]>);"),
    ("read_method", "pub fn read(&self, index: usize) -> Option<u8> {"),
    ("write_method", "pub fn write(&mut self, index: usize, value: u8) -> bool {"),
    ("release_method", "pub fn release(self) {}"),
    ("checked_first_extent", "let x = a.checked_add(b).filter(|&end| end <= n);"),
    ("checked_second_extent", "let y = c.checked_add(d).filter(|&end| end <= n);"),
    ("empty_first_guard", "(Some(_), Some(end)) if b == 0 =>"),
    ("empty_second_guard", "(Some(end), Some(_)) if d == 0 =>"),
    ("left_split", "let (left, right) = owner.split_at_mut(c);"),
    ("right_split", "let (left, right) = owner.split_at_mut(a);"),
    ("overlap_fallback", "(Some(end), Some(_)) => (Some(single(owner, a, end)), None),"),
)


def _fail(message: str) -> None:
    raise ValueError(message)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _location(text: str, offset: int) -> dict[str, int]:
    line = text.count("\n", 0, offset) + 1
    previous = text.rfind("\n", 0, offset)
    return {"line": line, "column": offset - previous}


def _source_bytes(path: str, data: bytes) -> str:
    if path != SOURCE or PurePosixPath(path).name != "views.rs":
        _fail("unexpected mutable source path")
    if type(data) is not bytes or not data:
        _fail("empty mutable source")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        _fail(f"mutable source is not UTF-8: {error}")
    if "\r" in text:
        _fail("mutable source must use LF line endings")
    return text


def map_source(path: str, data: bytes) -> dict[str, Any]:
    """Bind all source operations needed by the mutable-lease consumer."""
    text = _source_bytes(path, data)
    spans = []
    for label, needle in _NEEDLES:
        occurrences = [pos for pos in range(len(text)) if text.startswith(needle, pos)]
        if len(occurrences) != 1:
            _fail(f"{label} source occurrence is not unique")
        spans.append({"label": label, "needle": needle, **_location(text, occurrences[0])})
    positions = {row["label"]: row["line"] for row in spans}
    if not positions["checked_first_extent"] < positions["empty_first_guard"]:
        _fail("first extent is not checked before empty lease selection")
    if not positions["checked_second_extent"] < positions["empty_second_guard"]:
        _fail("second extent is not checked before empty lease selection")
    if not positions["left_split"] < positions["right_split"]:
        _fail("split branches are not ordered")
    return {
        "format": FORMAT,
        "path": path,
        "source_sha256": _digest(data),
        "spans": tuple((row["label"], row["line"], row["column"]) for row in spans),
    }


def validate(record: Any, path: str, data: bytes) -> bool:
    expected = map_source(path, data)
    if record != expected:
        _fail("mutable source map is stale")
    return True


def mutations(data: bytes) -> tuple[bytes, ...]:
    """Return adversarial source edits, each of which must invalidate the map."""
    text = _source_bytes(SOURCE, data)
    edits = (
        ("let x = a.checked_add(b).filter(|&end| end <= n);",
         "let x = a.checked_add(b).filter(|&end| end < n);"),
        ("(Some(_), Some(end)) if b == 0 =>",
         "(Some(_), Some(end)) if b != 0 =>"),
        ("let (left, right) = owner.split_at_mut(c);",
         "let (left, right) = owner.split_at_mut(a);"),
    )
    changed = []
    for old, new in edits:
        if text.count(old) != 1 or old == new:
            _fail("mutable source mutation site is not unique")
        changed.append(text.replace(old, new, 1).encode("utf-8"))
    return tuple(changed)

