"""Bounded lexical Rust body inventory. No type resolution or admission authority."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import a4, incremental, r0, storage  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402

IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]{0,63}")
TOKEN = re.compile(r"[ \t\r\n]+|//[^\n]*|/\*|[A-Za-z_0-9]+|'[a-z_][a-z_0-9]*|::|->|!=|"
                   r'"(?:[^"\\\r\n]|\\["\\nrt0])*"|[(){}\[\]?:;,.!+*/%&|=<>\-]')
CLOSE = {"(": ")", "[": "]", "{": "}"}
CONTROL = ("if", "match", "loop", "while", "for")
EXITS = ("return", "?", "panic!", "unwrap(", "break", "continue")
MACROS = ("assert", "assert_eq", "panic", "vec")
MAX_DEPTH = 128
PROFILE = "profiles/lifetime/calls.rs"


@dataclass(frozen=True)
class Body:
    path: str
    name: str
    start: int
    end: int
    calls: tuple
    controls: tuple
    exits: tuple
    method: bool
    sites: tuple


def _tokens(text):
    """Keep offsets in the original ASCII bytes, including skipped trivia."""
    require(type(text) is bytes and 0 < len(text) <= r0.MAX_SOURCE and text.isascii(),
            "invalid or oversized Rust source")
    source = text.decode("ascii")
    pos = len("#![forbid(unsafe_code)]") if source.startswith("#![forbid(unsafe_code)]") else 0
    tokens, stack, pairs = [], [], {}
    while pos < len(source):
        match = TOKEN.match(source, pos)
        require(match, f"unsupported Rust token at byte {pos}")
        word, start, pos = match[0], pos, match.end()
        require(not source.startswith(("///", "//!", "/**", "/*!"), start),
                "unsupported documentation attribute")
        if word.isspace() or word.startswith("//"):
            continue
        if word == "/*":
            level = 1
            while level:
                require(pos < len(source) and level <= MAX_DEPTH, "invalid block comment")
                if source.startswith("/*", pos):
                    level += 1
                    pos += 2
                elif source.startswith("*/", pos):
                    level -= 1
                    pos += 2
                else:
                    pos += 1
            continue
        if word.startswith('"'):
            require(not start or not (source[start-1].isalnum() or source[start-1] == "_"),
                    "unsupported literal prefix")
            word = '"'
        if word[0].isalpha() or word[0] == "_":
            require(IDENT.fullmatch(word), "identifier limit")
        if word in CLOSE:
            require(len(stack) < MAX_DEPTH, "delimiter depth limit")
            stack.append((len(tokens), CLOSE[word]))
        elif word in CLOSE.values():
            require(stack and stack[-1][1] == word, f"unmatched delimiter at byte {start}")
            opening, _ = stack.pop()
            pairs[opening] = len(tokens)
        tokens.append((word, start))
    require(not stack, "unclosed Rust delimiter")
    return tokens, pairs


def _functions(words, pairs, start, end, method=False):
    """Walk complete items. Never search ahead for a brace in the next declaration."""
    i = start
    while i < end:
        if words[i] == "pub":
            i += 1
        require(i < end, "missing Rust item")
        kind = words[i]
        if kind == "fn":
            require(i + 2 < end and IDENT.fullmatch(words[i+1]) and words[i+1] not in r0.EXCLUDED_NAMES
                    and words[i+1] != "_" and words[i+2] == "(", "unsupported function signature")
            close = pairs[i+2]
            j = close + 1
            if j < end and words[j] == "->":
                j += 1
                while j < end and words[j] not in ("{", ";", "fn"):
                    j += 1
                require(j > close + 2, "missing return type")
            require(j < end and words[j] == "{" and "fn" not in words[i+3:close]
                    and "{" not in words[i+3:close] and ";" not in words[i+3:close],
                    "Rust function without body")
            yield i, j, pairs[j], method
            i = pairs[j] + 1
        elif not method and kind in ("mod", "use", "impl", "struct", "enum"):
            j = i + 1
            while j < end and words[j] not in (";", "{", "fn"):
                require(IDENT.fullmatch(words[j]) or words[j].startswith("'")
                        or words[j] in ("::", "<", ">"), "unsupported item header")
                j += 1
            require(i+1 < j < end and words[j] == (";" if kind in ("use", "mod") else "{"),
                    "unsupported Rust item")
            header = words[i+1:j]
            if kind in ("impl", "struct", "enum"):
                require(IDENT.fullmatch(header[0]) and (len(header) == 1 or
                        (len(header) == 4 and header[1] == "<" and header[2].startswith("'")
                         and header[3] == ">")), "unsupported type header")
            if words[j] == ";":
                i = j + 1
                continue
            if kind == "impl":
                yield from _functions(words, pairs, j+1, pairs[j], True)
            else:
                require("fn" not in words[j+1:pairs[j]], "nested function declaration")
            i = pairs[j] + 1
        else:
            raise ValueError("unsupported Rust item")


def scan(path, text):
    require(type(path) is str and 0 < len(path) <= 256 and path.endswith(".rs"), "invalid Rust path")
    tokens, pairs = _tokens(text)
    words = [word for word, _ in tokens]
    bodies = []
    for fn, opening, closing, method in _functions(words, pairs, 0, len(words)):
        require(len(bodies) < a4.MAX_ITEMS, "Rust body limit")
        sites, controls, exits = [], set(), set()
        # A local binding can hide a free function. Treat simple parameter
        # and let names conservatively across the body, without typing them.
        bindings = {words[j] for j in range(fn+3, opening) if words[j+1] == ":"}
        for i in range(opening+1, closing):
            word, after = words[i], words[i+1]
            require(not word.startswith("'") and word not in ("fn", "impl", "trait", "mod", "macro_rules"),
                    "unsupported body item")
            require((word, after) != ("::", "<"), "unsupported generic call")
            if word == "let":
                j = i + 1 + (after == "mut")
                if j < closing and IDENT.fullmatch(words[j]):
                    bindings.add(words[j])
            if word in CONTROL:
                controls.add(word)
            if word in EXITS:
                exits.add(word)
            if IDENT.fullmatch(word) and word not in r0.EXCLUDED_NAMES and after == "!":
                require(word in MACROS and words[i-1] != "::" and words[i+2] in CLOSE, "unsupported Rust macro")
                if word == "panic":
                    exits.add("panic!")
            if after == "(" and IDENT.fullmatch(word) and word not in r0.EXCLUDED_NAMES:
                if word == "unwrap":
                    exits.add("unwrap(")
                previous = words[i-1]
                kind = ("method" if previous == "." else "qualified" if previous == "::" else
                        "bound" if word in bindings else "free")
                sites.append((word, tokens[i][1], kind))
        bodies.append(Body(path, words[fn+1], tokens[fn][1], tokens[closing][1]+1,
                           tuple(sorted({name for name, _, _ in sites})), tuple(sorted(controls)),
                           tuple(x for x in EXITS if x in exits), method, tuple(sites)))
    require(bodies, "Rust source has no function bodies")
    require(len({b.name for b in bodies}) == len(bodies), "duplicate Rust body name")
    return tuple(bodies)


def inventory(files, roots):
    require(type(files) is dict and 0 < len(files) <= a4.MAX_FILES
            and all(type(k) is str and len(k) <= 256 and type(v) is bytes for k, v in files.items())
            and sum(map(len, files.values())) <= a4.MAX_CRATE, "invalid Rust inventory")
    require(type(roots) is tuple and 0 < len(roots) <= a4.MAX_ITEMS
            and all(type(r) is str and IDENT.fullmatch(r) for r in roots)
            and len(roots) == len(set(roots)), "invalid Rust roots")
    bodies = tuple(body for path, text in sorted(files.items()) for body in scan(path, text))
    names = {body.name: body.method for body in bodies}
    require(len(names) == len(bodies) <= a4.MAX_ITEMS, "duplicate Rust body name or body limit")
    require(all(root in names for root in roots), "selected Rust root is missing")
    edges, unresolved = {}, []
    for body in bodies:
        targets = set()
        for name, offset, kind in body.sites:
            # Method syntax never binds a free function or conversely. In
            # particular, helper's callback apply is not the method Loans::apply.
            if name in names and kind == ("method" if names[name] else "free"):
                targets.add(name)
            else:
                unresolved.append(dict(path=body.path, caller=body.name, name=name, offset=offset))
        edges[body.name] = tuple(sorted(targets))
    disconnected = tuple(sorted(names.keys() - incremental.closure(roots, edges)))
    return dict(format="linura-verify.rust-bodies/v1",
                bodies=tuple(dict(path=b.path, name=b.name, start=b.start, end=b.end,
                                  calls=b.calls, controls=b.controls, exits=b.exits) for b in bodies),
                roots=roots, edges=edges, unresolved=tuple(sorted({s["name"] for s in unresolved})),
                unresolved_sites=tuple(unresolved), disconnected=disconnected)


def source_manifest(files):
    """Describe bounded, canonical relative paths and exact source bytes."""
    require(type(files) is dict and 0 < len(files) <= a4.MAX_FILES
            and all(type(path) is str and len(path) <= 256
                    and re.fullmatch(r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.rs", path)
                    and type(data) is bytes and 0 < len(data) <= r0.MAX_SOURCE
                    for path, data in files.items())
            and sum(map(len, files.values())) <= a4.MAX_CRATE, "invalid Rust source manifest")
    rows = tuple(dict(path=path, bytes=len(data), sha256=sha256(data).hexdigest())
                 for path, data in sorted(files.items()))
    return dict(format="linura-verify.rust-source-manifest/v1", files=rows,
                bytes=sum(row["bytes"] for row in rows))


def bind(report, files):
    """A bare graph can be bound to matching inputs. Never refresh a stale binding."""
    require(type(report) is dict and type(files) is dict, "invalid source binding")
    if "source_manifest" in report or "source_manifest_sha256" in report:
        validate(report, files)
        return report
    manifest = source_manifest(files)
    bound = dict(report, source_manifest=manifest,
                 source_manifest_sha256=sha256(canonical(manifest)).hexdigest())
    validate(bound, files)
    return bound


def controls(text):
    """Mutate actual tokens, leaving quoted text, comments and trailing space alone."""
    bodies = scan("control.rs", text)
    tokens, _ = _tokens(text)
    changed = []
    # Exits are sets per body. Removing one of several identical tokens
    # changes the source span without necessarily changing that set.
    for marker in ("return", "?"):
        for i, body in enumerate(bodies):
            if marker not in body.exits:
                continue
            sites = [start for word, start in tokens if word == marker and body.start <= start < body.end]
            if len(sites) == 1:
                start = sites[0]
                candidate = text[:start] + text[start+len(marker):]
                require(marker not in scan("control.rs", candidate)[i].exits, "retained exit marker")
                changed.append(candidate)
                break
        else:
            raise ValueError(f"missing unique mutation site for {marker}")
    last = bodies[-1].end - 1
    changed.append(text[:last] + text[last+1:])
    require(len(set(changed)) == 3 and text not in changed, "ineffective control")
    return tuple(changed)


def validate(report, files=None):
    """Check bare graph consistency or replay a bound report from current bytes."""
    require(type(report) is dict and report.get("format") == "linura-verify.rust-bodies/v1"
            and type(report.get("bodies")) is tuple and type(report.get("roots")) is tuple and report["roots"]
            and type(report.get("edges")) is dict and type(report.get("unresolved")) is tuple
            and type(report.get("unresolved_sites")) is tuple
            and type(report.get("disconnected")) is tuple, "invalid body inventory")
    require(all(type(b) is dict and type(b.get("name")) is str for b in report["bodies"])
            and all(type(s) is dict and type(s.get("name")) is str for s in report["unresolved_sites"]),
            "malformed body inventory")
    names = {body["name"] for body in report["bodies"]}
    edges = report["edges"]
    require(all(type(name) is str for name in report["roots"])
            and all(type(targets) is tuple and all(type(name) is str for name in targets)
                    for targets in edges.values()), "invalid graph names")
    require(len(names) == len(report["bodies"]) and names == edges.keys()
            and names.issuperset(report["roots"]) and all(names.issuperset(v) for v in edges.values())
            and report["disconnected"] == tuple(sorted(names - incremental.closure(report["roots"], edges)))
            and report["unresolved"] == tuple(sorted({s["name"] for s in report["unresolved_sites"]})),
            "inconsistent body inventory")
    manifest_keys = {"source_manifest", "source_manifest_sha256"}
    if files is None:
        require(not manifest_keys.intersection(report), "bound report requires source files")
        return

    # Derive all rows from the supplied inputs. Never sum or hash candidate rows.
    expected = source_manifest(files)
    manifest = report.get("source_manifest")
    require(type(manifest) is dict and manifest == expected
            and type(manifest["bytes"]) is int
            and all(type(row) is dict and type(row["bytes"]) is int for row in manifest["files"]),
            "source manifest does not match files")
    require(type(report.get("source_manifest_sha256")) is str
            and report["source_manifest_sha256"] == sha256(canonical(expected)).hexdigest(),
            "source manifest digest mismatch")
    bare = {k: v for k, v in report.items() if k not in manifest_keys}
    actual = inventory(files, report["roots"])
    require(bare == actual and canonical(bare) == canonical(actual), "source bytes do not match report")


def repository_inventory(root):
    path = Path(root).resolve() / PROFILE
    files = {PROFILE: storage.read_regular(path, r0.MAX_SOURCE, "lifetime caller")}
    return bind(inventory(files, ("main",)), files)


if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        checking = args[:1] == ["--check"]
        if checking:
            require(len(args) >= 2, "expected a saved report")
            saved, args = Path(args[1]).absolute(), args[2:]
        require(len(args) <= 1, "expected at most one checkout")
        checkout = Path(args[0]) if args else Path(__file__).resolve().parents[1]
        # Compare the complete command output, including the fixed main root.
        # The saved report never chooses a source path or controls a read limit.
        data = (json.dumps(repository_inventory(checkout), sort_keys=True) + "\n").encode("ascii")
        if checking:
            require(storage.read_regular(saved, len(data), "body inventory") == data,
                    "saved inventory differs from current source")
        sys.stdout.buffer.write(data)
    except (ValueError, OSError) as exc:
        sys.exit(f"Inventory failed: {exc}")
