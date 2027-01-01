"""Checked source correspondence for the A9 shared-view fixture."""

from __future__ import annotations

import hashlib
from pathlib import PurePosixPath
from typing import Any

FORMAT = "linura-verify.shared-source-map/v1"
SOURCE = "profiles/borrow/views.rs"
_NEEDLES = (
    ("loan_type", "pub struct Loan<'a>(&'a [u8]);"),
    ("acquire_signature", "pub fn acquire(owner: &[u8], start: usize, count: usize) -> Option<Loan<'_>> {"),
    ("checked_extent", "let end = start.checked_add(count)?;"),
    ("acquire_slice", "owner.get(start..end).map(Loan)"),
    ("subloan_method", "pub fn subloan(&self, start: usize, count: usize) -> Option<Loan<'_>> {"),
    ("read_method", "pub fn read(&self, index: usize) -> Option<u8> {"),
    ("release_method", "pub fn release(self) {}"),
    ("update_signature", "pub fn update(owner: &mut [u8], index: usize, value: u8) -> bool {"),
    ("update_get_mut", "if let Some(slot) = owner.get_mut(index) {"),
    ("update_assign", "*slot = value;"),
)


def _fail(message: str) -> None:
    raise ValueError(message)


def _location(text: str, offset: int) -> tuple[int, int]:
    line = text.count("\n", 0, offset) + 1
    previous = text.rfind("\n", 0, offset)
    return line, offset - previous


def map_source(path: str, data: bytes) -> dict[str, Any]:
    if path != SOURCE or PurePosixPath(path).name != "views.rs":
        _fail("unexpected shared source path")
    if type(data) is not bytes or not data:
        _fail("empty shared source")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        _fail(f"shared source is not UTF-8: {error}")
    if "\r" in text:
        _fail("shared source must use LF line endings")
    rows = []
    for label, needle in _NEEDLES:
        positions = [pos for pos in range(len(text)) if text.startswith(needle, pos)]
        if len(positions) != 1:
            _fail(f"{label} source occurrence is not unique")
        line, column = _location(text, positions[0])
        rows.append((label, line, column))
    lines = {label: line for label, line, _ in rows}
    if not lines["acquire_signature"] < lines["checked_extent"] < lines["acquire_slice"]:
        _fail("acquisition does not check extent before slicing")
    if not lines["subloan_method"] < lines["read_method"] < lines["release_method"]:
        _fail("loan methods are not ordered")
    if not lines["update_signature"] < lines["update_get_mut"] < lines["update_assign"]:
        _fail("mutable update is not checked before assignment")
    return {
        "format": FORMAT,
        "path": path,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "spans": tuple(rows),
    }


def validate(record: Any, path: str, data: bytes) -> bool:
    if record != map_source(path, data):
        _fail("shared source map is stale")
    return True


def mutations(data: bytes) -> tuple[bytes, ...]:
    text = map_source(SOURCE, data)
    edits = (
        ("let end = start.checked_add(count)?;", "let end = start + count;"),
        ("owner.get(start..end).map(Loan)", "owner.get(start..end).map(|_| Loan(&[]))"),
        ("*slot = value;", "let _ = value;"),
    )
    out = []
    raw = data.decode("utf-8")
    for old, new in edits:
        if raw.count(old) != 1:
            _fail("shared mutation site is not unique")
        out.append(raw.replace(old, new, 1).encode("utf-8"))
    return tuple(out)

