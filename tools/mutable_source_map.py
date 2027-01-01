"""Checked source correspondence for the A10 mutable-lease fixture.

The model and Rust driver are separate artifacts. This mapper binds the
reviewed Rust operations and branch guards to the source used by the
mutable-lease replay. Only the pinned Rust campaign executes controls.
"""

from __future__ import annotations

import hashlib
from typing import Any

from tools import evidence, r0
from tools.repository import require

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
    if type(path) is not str or path != SOURCE:
        _fail("unexpected mutable source path")
    if type(data) is not bytes or not 0 < len(data) <= r0.MAX_SOURCE:
        _fail("invalid mutable source size")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        _fail(f"mutable source is not UTF-8: {error}")
    if "\r" in text or not text.endswith("\n"):
        _fail("mutable source must use LF line endings")
    return text


def map_source(path: str, data: bytes) -> dict[str, Any]:
    """Bind all source operations needed by the mutable-lease consumer."""
    text = _source_bytes(path, data)
    from tools import pair_program

    spans = []
    previous = -1
    for label, needle in _NEEDLES:
        require(text.count(needle) == 1, f"{label} source occurrence is not unique")
        position = text.index(needle)
        require(position > previous, "mutable operations are not ordered")
        previous = position
        place = _location(text, position)
        spans.append((label, place["line"], place["column"]))
    # The location map alone cannot distinguish code, comments or strings.
    # Require the same complete, reviewed bytes as the ordered guard replay.
    digest = _digest(data)
    require(digest == pair_program.REVIEWED and all(pair_program.project(data).values()),
            "unreviewed mutable source")
    return dict(format=FORMAT, path=path, source_sha256=digest, spans=spans)


def validate(record: Any, path: str, data: bytes) -> bool:
    expected = map_source(path, data)
    if evidence.canonical(record) != evidence.canonical(expected):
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


# These mutations preserve which requests were accepted. The ordered pair
# decision mask cannot distinguish their read, write or returned-place effects.
EFFECTS = {
    "read": (b".get(index).copied()", b".get(index).copied().map(|x| x ^ 1)"),
    "write": (b"*slot = value;", b"*slot = value ^ 1;"),
    "forward": (b"(Some(single(left, a, x)), Some(single(right, 0, d)))",
                b"(Some(single(right, 0, d)), Some(single(left, a, x)))"),
    "reverse": (b"(Some(single(right, 0, b)), Some(single(left, c, y)))",
                b"(Some(single(left, c, y)), Some(single(right, 0, b)))"),
}


def effect_rows(data, expected):
    """Project two live singleton leases from the existing Lean-checked transcript."""
    rows, offset = {}, 0
    from tools import shared_views

    require(len(data) == 7 * shared_views.TRIALS, "incomplete mutable histories")
    for pos in range(0, len(data), 7):
        n, a, b, c, d, i, order = case = data[pos:pos+7]
        end = offset + 17 + 2*n
        row, offset = expected[offset:end], end
        if b == d == 1 and a < n and c < n and a != c and i == 0:
            require(case not in rows and order in (0, 1) and n <= 4 and len(row) == 17 + 2*n,
                    "invalid singleton case")
            rows[case] = row
    require(len(rows) == 40 and offset == len(expected), "incomplete singleton transcript")
    return rows


def prediction(kind, rows):
    out = bytearray()
    for (n, a, b, c, d, i, order), row in rows.items():
        changed = bytearray(row)
        if kind == "read":
            # The three pairs of probes and the survivor each return a byte.
            for index in (1, 3, 6, 8, 11, 13, 15):
                require(row[index-1] == 2, "missing singleton probe")
                changed[index] ^= 1
        elif kind == "write":
            # Only writes can produce 201/202. Initial bytes are <= 60,
            # status bytes are <= 2 and the later owner update writes 249.
            changed = bytes(v ^ 1 if v in (201, 202) else v for v in row)
        elif kind in ("forward", "reverse"):
            if (a < c) == (kind == "forward"):
                changed = rows[bytes((n, c, d, a, b, i, order))]
        else:
            raise ValueError("unknown mutable effect")
        require((changed != row) == (kind in ("read", "write") or (a < c) == (kind == "forward")),
                "ineffective mutable effect")
        out.extend(changed)
    return bytes(out)


def exercise(inputs, data, expected, work, run):
    """Reuse the checked driver and compile all controls together at each optimization."""
    from tools import a1

    rows = effect_rows(data, expected)
    files = {"leases.bin": b"".join(rows)}
    driver = inputs["corpus.rs"]
    require(driver.count(b"fn main()") == 1, "changed mutable driver entry")
    lines, calls, outputs = [], [], []
    for name, (site, replacement) in EFFECTS.items():
        source = inputs["views.rs"]
        require(source.count(site) == 1, "ambiguous mutable effect")
        candidate = source.replace(site, replacement)
        require(candidate != source, "unchanged mutable effect")
        files[f"{name}/views.rs"] = candidate
        files[f"{name}.rs"] = driver.replace(b"fn main()", b"pub fn main()")
        lines.append(f"mod {name};")
        calls.append(f"{name}::main().unwrap();")
        outputs.append(prediction(name, rows))
    lines.extend(["fn main() {", *calls, "}"])
    require(len(set(outputs)) == len(EFFECTS) == 4, "duplicate mutable effect")
    work.mkdir()
    for key, raw in files.items():
        path = work / key
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
    target = b"".join(outputs)
    debug, optimized = a1.rust_outputs(run, work, lines, len(target))
    require(debug == optimized == target, "mutable effect disagreement")
    require(all((work / key).read_bytes() == raw for key, raw in files.items())
            and (work / "__driver.rs").read_bytes() == "\n".join(lines).encode("ascii"),
            "changed mutable controls")
