"""Build a bounded Rust body inventory and diagnostic call graph.

This scanner is deliberately not a Rust parser. It is a fail-closed inventory
control that records where source correspondence still needs a real parser.
"""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

from tools.repository import require

FUNCTION = re.compile(rb"\bfn\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>{}]*>)?\s*\(")
CALL = re.compile(rb"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
CONTROL = {b"if", b"match", b"loop", b"while", b"for", b"return", b"panic", b"assert", b"assert_eq"}
EXTERNAL = {b"Some", b"None", b"Ok", b"Err", b"Vec", b"Option", b"Result", b"unwrap", b"map", b"any", b"all"}
EXITS = (b"return", b"?", b"panic!", b"unwrap(", b"break", b"continue")


@dataclass(frozen=True)
class Body:
    path: str
    name: str
    start: int
    end: int
    calls: tuple
    controls: tuple
    exits: tuple


def _close(text, opening):
    depth = 0
    quoted = False
    escaped = False
    for index in range(opening, len(text)):
        byte = text[index]
        if escaped:
            escaped = False
            continue
        if byte == 92 and quoted:
            escaped = True
            continue
        if byte == 34:
            quoted = not quoted
            continue
        if quoted:
            continue
        if byte == 123:
            depth += 1
        elif byte == 125:
            depth -= 1
            if depth == 0:
                return index + 1
            require(depth > 0, "closing brace before Rust body")
    raise ValueError("unclosed Rust body")


def scan(path, text):
    require(type(path) is str and path.endswith(".rs") and type(text) is bytes, "invalid Rust source")
    bodies = []
    for match in FUNCTION.finditer(text):
        opening = text.find(b"{", match.end())
        require(opening >= 0, "Rust function without body")
        end = _close(text, opening)
        body = text[opening:end]
        name = match.group(1).decode("ascii")
        calls = tuple(sorted({call for call in CALL.findall(body) if call not in CONTROL}))
        controls = tuple(sorted({token.decode("ascii") for token in
                                 re.findall(rb"\b(if|match|loop|while|for)\b", body)}))
        exits = tuple(token.decode("ascii") for token in EXITS if token in body)
        bodies.append(Body(path, name, match.start(), end, tuple(x.decode("ascii") for x in calls), controls, exits))
    require(bodies, "Rust source has no function bodies")
    names = [body.name for body in bodies]
    require(len(names) == len(set(names)), "duplicate Rust body name")
    return tuple(bodies)


def inventory(files, roots):
    require(type(files) is dict and files and type(roots) is tuple and roots, "empty Rust inventory")
    bodies = tuple(body for path, text in sorted(files.items()) for body in scan(path, text))
    names = {body.name for body in bodies}
    require(all(root in names for root in roots), "selected Rust root is missing")
    edges = {body.name: tuple(name for name in body.calls if name in names) for body in bodies}
    unresolved = tuple(sorted({name for body in bodies for name in body.calls
                               if name not in names and name.encode("ascii") not in EXTERNAL}))
    reachable = set(roots)
    changed = True
    while changed:
        changed = False
        for name in tuple(reachable):
            before = len(reachable)
            reachable.update(edges.get(name, ()))
            changed |= len(reachable) != before
    disconnected = tuple(sorted(names - reachable))
    return dict(format="linura-verify.rust-bodies/v1",
                bodies=tuple(dict(path=b.path, name=b.name, start=b.start, end=b.end,
                                  calls=b.calls, controls=b.controls, exits=b.exits) for b in bodies),
                roots=roots, edges=edges, unresolved=unresolved, disconnected=disconnected)


def controls(text):
    require(type(text) is bytes, "invalid Rust control input")
    return (
        text.replace(b"return;", b"break;", 1),
        text.replace(b"?;", b";", 1),
        text[:-1],
    )


def validate(report):
    require(type(report) is dict and report.get("format") == "linura-verify.rust-bodies/v1"
            and type(report.get("bodies")) is tuple and report.get("roots")
            and type(report.get("edges")) is dict and type(report.get("unresolved")) is tuple
            and type(report.get("disconnected")) is tuple, "invalid body inventory")


def repository_inventory(root):
    """Inventory one real reviewed profile; callers can extend the path set."""
    root = Path(root).resolve()
    path = root / "profiles/lifetime/calls.rs"
    require(path.is_file() and path.resolve() == path, "missing lifetime caller")
    report = inventory({"profiles/lifetime/calls.rs": path.read_bytes()}, ("main",))
    validate(report)
    return report


if __name__ == "__main__":
    checkout = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]
    print(json.dumps(repository_inventory(checkout), sort_keys=True))
