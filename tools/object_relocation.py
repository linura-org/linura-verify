"""Deterministic object relocation and loading checks for the F6 relation.

This module treats object bytes as data.  It does not invoke a linker, loader,
or native instruction.  A consumer supplies the expected object roots and
startup dependencies; the checker rejects a stale or altered relation before
returning a linked image record.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any

MAX_OBJECTS = 32
MAX_OBJECT_BYTES = 1 << 20
MAX_IMAGE_BYTES = 4 << 20
LOAD_ALIGNMENT = 0x1000
MIN_LOAD = LOAD_ALIGNMENT
MAX_LOAD = 1 << 48


def _fail(message: str) -> None:
    raise ValueError(message)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hex_digest(value: Any, label: str) -> str:
    if type(value) is not str or len(value) != 64 or value != value.lower():
        _fail(f"invalid {label} digest")
    try:
        int(value, 16)
    except ValueError:
        _fail(f"invalid {label} digest")
    return value


def _text_tuple(values: Any, label: str) -> tuple[str, ...]:
    if type(values) is not tuple or not all(type(value) is str and value for value in values):
        _fail(f"invalid {label}")
    if len(set(values)) != len(values):
        _fail(f"duplicate {label}")
    return values


def _relocation_digest(symbol: str, relation: str, target_root: str) -> str:
    return _digest(f"{symbol}\0{relation}\0{target_root}".encode("ascii"))


def _manifest_root(objects: tuple[dict[str, Any], ...], entry: str, load_base: int,
                   startup: tuple[str, ...]) -> str:
    """Commit every ordered manifest and consumer binding without carrying bytes."""
    records = []
    for obj in objects:
        _check_manifest(obj)
        records.append({
            "name": obj["name"],
            "object_sha256": obj["object_sha256"],
            "relation": obj["relation"],
            "exports": list(obj["exports"]),
            "relocations": [{
                "offset": row["offset"],
                "symbol": row["symbol"],
                "target_root": row["target_root"],
                "target_digest": row["target_digest"],
                "addend": row["addend"],
                "width": row["width"],
            } for row in obj["relocations"]],
            "startup": list(obj["startup"]),
        })
    payload = {"objects": records, "entry": entry, "load_base": load_base, "startup": list(startup)}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return _digest(encoded)


def object_manifest(name: str, data: bytes, relation: str, exports=(), relocations=(), startup=()):
    """Build a consumer-checkable object manifest from exact inert bytes."""
    if type(name) is not str or not name:
        _fail("invalid object name")
    if type(data) is not bytes or not 0 < len(data) <= MAX_OBJECT_BYTES:
        _fail("invalid object bytes")
    relation = _hex_digest(relation, "relation")
    exports = _text_tuple(exports, "exports")
    startup = _text_tuple(startup, "startup dependencies")
    if type(relocations) is not tuple:
        _fail("invalid relocations")
    normalized = []
    seen = set()
    for raw in relocations:
        if type(raw) is not dict:
            _fail("invalid relocation")
        offset, symbol = raw.get("offset"), raw.get("symbol")
        target_root = raw.get("target_root")
        width = raw.get("width", 8)
        if type(offset) is not int or offset < 0 or type(width) is not int or width not in (4, 8):
            _fail("invalid relocation range")
        if offset + width > len(data) or type(symbol) is not str or not symbol:
            _fail("invalid relocation target")
        target_root = _hex_digest(target_root, "relocation target root")
        if symbol in seen:
            _fail("duplicate relocation")
        seen.add(symbol)
        normalized.append({
            "offset": offset,
            "symbol": symbol,
            "width": width,
            "target_root": target_root,
            "target_digest": _relocation_digest(symbol, relation, target_root),
            "addend": raw.get("addend", 0),
        })
    if any(type(row["addend"]) is not int for row in normalized):
        _fail("invalid relocation addend")
    return {
        "name": name,
        "bytes": data,
        "object_sha256": _digest(data),
        "relation": relation,
        "exports": exports,
        "startup": startup,
        "startup_digest": _digest("\0".join(startup).encode("utf-8")),
        "relocations": tuple(normalized),
    }


def _check_manifest(obj: dict[str, Any]) -> None:
    if type(obj) is not dict:
        _fail("invalid object manifest")
    required = ("name", "bytes", "object_sha256", "relation", "exports", "startup",
                "startup_digest", "relocations")
    if set(obj) != set(required):
        _fail("incomplete object manifest")
    expected = object_manifest(obj["name"], obj["bytes"], obj["relation"], obj["exports"],
                               obj["relocations"], obj["startup"])
    if obj.get("object_sha256") != expected["object_sha256"]:
        _fail("object bytes do not match its proof root")
    if obj.get("startup_digest") != expected["startup_digest"]:
        _fail("startup dependency proof is stale")
    for actual, wanted in zip(obj["relocations"], expected["relocations"], strict=True):
        if actual != wanted:
            _fail("relocation proof is stale or its target changed")


def manifest_root(objects, *, entry: str, startup=(), load_base: int = LOAD_ALIGNMENT) -> str:
    """Return a consumer-owned commitment before linking the candidate."""
    if type(objects) is not tuple or type(startup) is not tuple:
        _fail("invalid manifest commitment inputs")
    if type(entry) is not str or not entry:
        _fail("invalid entry")
    if type(load_base) is not int:
        _fail("invalid load address")
    return _manifest_root(objects, entry, load_base, startup)


def link(objects, *, entry: str, startup=(), load_base: int = LOAD_ALIGNMENT):
    """Link reviewed objects into a deterministic image, without executing it."""
    if type(objects) is not tuple or not 0 < len(objects) <= MAX_OBJECTS:
        _fail("invalid object count")
    if type(startup) is not tuple:
        _fail("invalid requested startup dependencies")
    startup = _text_tuple(startup, "requested startup dependencies")
    if type(entry) is not str or not entry:
        _fail("invalid entry")
    if type(load_base) is not int or load_base < MIN_LOAD or load_base >= MAX_LOAD or load_base % LOAD_ALIGNMENT:
        _fail("invalid load address")
    for obj in objects:
        if type(obj) is not dict:
            _fail("invalid object manifest")
        _check_manifest(obj)
    names = [obj["name"] for obj in objects]
    if len(set(names)) != len(names):
        _fail("duplicate object name")
    declared_startup = tuple(dep for obj in objects for dep in obj["startup"])
    if tuple(sorted(declared_startup)) != tuple(sorted(startup)):
        _fail("startup dependency set changed")
    symbols = {}
    symbol_roots = {}
    image = bytearray()
    roots = []
    starts = []
    for obj in objects:
        offset = (len(image) + 15) & ~15
        image.extend(b"\0" * (offset - len(image)))
        start = load_base + offset
        starts.append(start)
        for symbol in obj["exports"]:
            if symbol in symbols:
                _fail("duplicate exported symbol")
            symbols[symbol] = start
            symbol_roots[symbol] = obj["object_sha256"]
        image.extend(obj["bytes"])
        roots.append(obj["object_sha256"])
    if len(image) > MAX_IMAGE_BYTES:
        _fail("linked image exceeds limit")
    for obj, start in zip(objects, starts, strict=True):
        for relocation in obj["relocations"]:
            if relocation["symbol"] not in symbols:
                _fail("relocation target is unresolved")
            target = relocation["symbol"]
            if relocation["target_root"] != symbol_roots[target]:
                _fail("relocation target root changed")
            if relocation["target_digest"] != _relocation_digest(target, obj["relation"], relocation["target_root"]):
                _fail("relocation target digest is stale")
            value = symbols[target] + relocation["addend"]
            limit = 1 << (8 * relocation["width"])
            if not 0 <= value < limit:
                _fail("relocation value overflows its field")
            image[start - load_base + relocation["offset"]:start - load_base + relocation["offset"] + relocation["width"]] = value.to_bytes(relocation["width"], "little")
    raw = bytes(image)
    return {
        "objects": objects,
        "object_roots": tuple(roots),
        "entry": entry,
        "startup": startup,
        "load_base": load_base,
        "symbols": symbols,
        "image": raw,
        "image_sha256": _digest(raw),
        "relations": tuple(obj["relation"] for obj in objects),
        "manifest_root": _manifest_root(tuple(objects), entry, load_base, startup),
    }


def _pins(values: Any, label: str) -> tuple[str, ...]:
    if type(values) is not tuple or not values:
        _fail(f"missing {label} pins")
    return tuple(_hex_digest(value, label) for value in values)


def load(linked: dict[str, Any], *, expected_roots, expected_relations, expected_manifest_root):
    """Rebuild once and compare all declared identities to independent pins."""
    if type(linked) is not dict:
        _fail("invalid linked record")
    roots = _pins(expected_roots, "object root")
    relations = _pins(expected_relations, "relation")
    manifest_root = _hex_digest(expected_manifest_root, "manifest root")
    declared_roots, declared_relations = linked.get("object_roots"), linked.get("relations")
    if type(declared_roots) is not tuple or type(declared_relations) is not tuple:
        _fail("missing declared identities")
    if declared_roots != roots or declared_relations != relations:
        _fail("linked object identity changed")
    rebuilt = link(linked["objects"], entry=linked["entry"], startup=linked["startup"],
                   load_base=linked["load_base"])
    if rebuilt["object_roots"] != roots or rebuilt["relations"] != relations:
        _fail("rebuilt object identity changed")
    if rebuilt["manifest_root"] != manifest_root:
        _fail("manifest commitment changed")
    if linked.get("manifest_root") != manifest_root:
        _fail("declared manifest commitment changed")
    if linked.get("image_sha256") != _digest(linked.get("image", b"")) or rebuilt["image"] != linked.get("image"):
        _fail("linked image bytes are stale or altered")
    if rebuilt["image_sha256"] != linked.get("image_sha256"):
        _fail("linked image identity mismatch")
    if linked.get("symbols") != rebuilt["symbols"] or linked.get("entry") not in rebuilt["symbols"]:
        _fail("entry or symbol table changed")
    return {"entry": rebuilt["entry"], "load_base": rebuilt["load_base"],
            "image_sha256": rebuilt["image_sha256"], "objects": len(roots)}


def _read_bounded_regular_file(path: Path) -> bytes:
    """Read a regular, non-symlink file without exceeding the object limit."""
    if path.is_symlink():
        _fail("input is not a regular non-symlink file")
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        _fail(f"cannot open regular input: {error.strerror or error}")
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            _fail("input is not a regular non-symlink file")
        if metadata.st_size <= 0 or metadata.st_size > MAX_OBJECT_BYTES:
            _fail("input exceeds object byte limit")
        chunks = []
        total = 0
        while total <= MAX_OBJECT_BYTES:
            chunk = os.read(descriptor, min(65536, MAX_OBJECT_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        data = b"".join(chunks)
        if len(data) != metadata.st_size or len(data) > MAX_OBJECT_BYTES:
            _fail("input changed during bounded read")
        return data
    finally:
        os.close(descriptor)


def manifest_from_path(path: Path, relation: str):
    """Read one regular repository file as inert bytes for the CLI diagnostic."""
    data = _read_bounded_regular_file(path)
    return object_manifest(path.name, data, relation, exports=(path.name,))


def main(argv=None):
    parser = argparse.ArgumentParser(description="check inert object relocation and loading")
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    data = _read_bounded_regular_file(args.path)
    relation = _digest(data)
    obj = object_manifest(args.path.name, data, relation, exports=(args.path.name,))
    expected_manifest_root = manifest_root(
        (obj,), entry=obj["name"], startup=(), load_base=LOAD_ALIGNMENT)
    linked = link((obj,), entry=obj["name"], startup=())
    print(json.dumps(load(
        linked,
        expected_roots=(obj["object_sha256"],),
        expected_relations=(obj["relation"],),
        expected_manifest_root=expected_manifest_root,
    ), sort_keys=True))

if __name__ == "__main__":
    main()
