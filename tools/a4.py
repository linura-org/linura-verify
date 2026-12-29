"""Data-only Rust module and direct-call extraction for the F2 byte profile."""

from graphlib import CycleError
from hashlib import sha256
import re

from tools import a2, incremental, r0, storage
from tools.evidence import canonical, reference
from tools.repository import require

PROFILE = "A4/v1"
MAX_FILES = 32
MAX_ITEMS = 128
MAX_MODULE_DEPTH = 16
MAX_CRATE = 256 * 1024
MAX_EXPANDED = 4096
IDENT = re.compile(r"[a-z][a-z0-9_]{0,63}")


def stop(file, offset, message, kind="UNSUPPORTED"):
    raise r0.SourceError(f"{file}: {message}", offset, kind=kind, entry=file)


def uncomment(data):
    """Mask ordinary comments without shifting any byte spans. No strings or attributes."""
    masked = bytearray(data)
    i = 0
    while i < len(data):
        if data.startswith((b"//!", b"/*!", b"///", b"/**"), i):
            raise r0.SourceError("documentation attributes", i, kind="UNSUPPORTED")
        if data.startswith(b"//", i):
            end = data.find(b"\n", i)
            end = len(data) if end < 0 else end
        elif data.startswith(b"/*", i):
            end, level = i + 2, 1
            while end < len(data) and level:
                if data.startswith(b"/*", end):
                    level += 1
                    end += 2
                elif data.startswith(b"*/", end):
                    level -= 1
                    end += 2
                else:
                    end += 1
            if level:
                raise r0.SourceError("unterminated comment", i)
        else:
            i += 1
            continue
        masked[i:end] = b" " * (end - i)
        i = end
    return bytes(masked)


class ModuleParser(a2.DirectCalls):
    def __init__(self, data):
        super().__init__(uncomment(data))
        self.digest = sha256(data).hexdigest()

    def name(self):
        if len(self.word) > 64:
            self.fail("identifier limit", "INCONCLUSIVE")
        return super().name()

    def starts_call(self):
        return (self.word in ("crate", "self", "super") or
                (self.word not in r0.EXCLUDED_NAMES and r0.NAME.fullmatch(self.word)
                 and self.tokens[self.index + 1][0] in ("(", ":")))

    def argument(self, depth):
        if self.starts_call():
            return self.call(depth + 1)
        return super().argument(depth)

    def call(self, depth):
        if depth > 32:
            self.fail("nested call limit", "INCONCLUSIVE")
        start = self.tokens[self.index][1]
        parts = []
        while True:
            if len(parts) > MAX_MODULE_DEPTH + 1:
                self.fail("path depth limit", "INCONCLUSIVE")
            token = self.take() if self.word in ("crate", "self", "super") else self.name()
            parts.append(token[0])
            if self.word != ":":
                break
            colon = self.take()
            if self.tokens[self.index][1] != colon[2]:
                self.fail("split path separator")
            self.take(":")
        if len(parts) == 1 and parts[0] in self.declarations and parts[0] != self.entry[0]:
            self.fail("call through a local", "UNSUPPORTED")
        args = self.arguments(depth)
        return ["call", parts, start, token[2], *args]

    def expression_tree(self):
        if self.starts_call():
            return self.call(1)
        return r0.Parser.expression_tree(self)

    def items(self, crate, file, scope=(), *, inline=False):
        while self.word and self.word != "}":
            start = self.tokens[self.index][1]
            public = self.word == "pub"
            if public:
                self.take()
            if self.word == "mod":
                self.take()
                name, pos, _ = self.name()
                path = (*scope, name)
                crate.declare(file, path, pos, public, module=True)
                if self.word == ";":
                    self.take()
                    crate.external(file, path, pos)
                else:
                    self.take("{")
                    self.items(crate, file, path, inline=True)
                    self.take("}")
            elif self.word == "fn":
                row = self.function()
                path = (*scope, row["entry"])
                crate.declare(file, path, start, public, module=False)
                row.update(file=file, span=[start, self.tokens[self.index - 1][2]], public=public)
                crate.functions[path] = row
            else:
                self.fail("expected a function or module", "UNSUPPORTED")
        if not inline and self.word:
            self.fail("unmatched closing brace")


class Crate:
    parser = ModuleParser
    profile = PROFILE

    def __init__(self, files):
        self.files, self.used = files, set()
        self.functions, self.visibility = {}, {}

    def declare(self, file, path, pos, public, *, module):
        if path in self.visibility:
            stop(file, pos, "duplicate or ambiguous item", "INVALID")
        if len(self.visibility) >= MAX_ITEMS or len(path) > MAX_MODULE_DEPTH + (not module):
            stop(file, pos, "item or module depth limit", "INCONCLUSIVE")
        self.visibility[path] = public

    def parse(self, file, scope):
        if file in self.used:
            stop(file, 0, "aliased module file", "INVALID")
        self.used.add(file)
        try:
            self.parser(self.files[file]).items(self, file, scope)
        except r0.SourceError as exc:
            if exc.entry is not None:
                raise
            stop(file, exc.offset, exc.reason, exc.kind)

    def external(self, file, path, pos):
        stem = "/".join(path)
        candidates = [p for p in (stem + ".rs", stem + "/mod.rs") if p in self.files]
        if len(candidates) != 1:
            stop(file, pos, "missing or ambiguous module", "INVALID")
        self.parse(candidates[0], path)

    def resolve(self, scope, parts, file, pos):
        base, rest = scope, list(parts)
        if rest[0] == "crate":
            base = ()
            rest.pop(0)
        elif rest[0] == "self":
            rest.pop(0)
        else:
            while rest and rest[0] == "super":
                if not base:
                    stop(file, pos, "path escapes crate", "INVALID")
                base = base[:-1]
                rest.pop(0)
        path = (*base, *rest)
        if not rest or path not in self.functions:
            stop(file, pos, "unresolved direct call")
        for i in range(1, len(path) + 1):
            if not self.visibility[path[:i]] and scope[:i - 1] != path[:i - 1]:
                stop(file, pos, "inaccessible item", "INVALID")
        return "::".join(path)

    def edges(self, path, row):
        file = row["file"]
        expressions = [e for _, e in row["bindings"]] + [row["result"]]
        if len(expressions) > incremental.MAX_PREMISES:
            stop(file, row["span"][0], "body size limit", "INCONCLUSIVE")
        if not any(e[0] == "call" for e in expressions):
            return []
        calls, slots = [], [0, 1]

        def lower(expr):
            if type(expr) is int:
                return slots[expr]
            _, parts, start, end, a, b = expr
            name = self.resolve(path[:-1], parts, file, start)
            args = [lower(a), lower(b)]
            if len(calls) >= incremental.MAX_PREMISES:
                stop(file, start, "call count limit", "INCONCLUSIVE")
            calls.append(dict(callee=name, span=[start, end], args=args))
            return len(calls) + 1

        for e in expressions:
            if e[0] != "call":
                stop(file, row["span"][0], "mixed arithmetic and call body")
            slots.append(lower(e))
        return calls


    def encode(self, name, functions, indices):
        row = functions[name]
        if row["calls"]:
            return [name, [[indices[c["callee"]], *c["args"]] for c in row["calls"]]]
        return [name, *row["parameters"], row["bindings"], row["result"]]


def dependencies(functions):
    return {name: incremental.Fact(canonical(row), tuple((f"call{i}", edge["callee"])
            for i, edge in enumerate(row["calls"]))) for name, row in sorted(functions.items())}


def extract(files, roots):
    """Extract a closed crate. Every function is checked, including unrequested code."""
    return extract_crate(files, roots, Crate)


def extract_crate(files, roots, crate_type):
    require(type(files) is dict and "lib.rs" in files and len(files) <= MAX_FILES, "wrong crate file scope")
    require(all(type(p) is str and re.fullmatch(r"(?:[a-z][a-z0-9_]*/)*[a-z][a-z0-9_]*\.rs", p)
                and type(v) is bytes for p, v in files.items()), "invalid crate file")
    require(sum(map(len, files.values())) <= MAX_CRATE, "crate size limit")
    for name, data in files.items():
        if len(data) > r0.MAX_SOURCE:
            stop(name, r0.MAX_SOURCE, "file size limit", "INCONCLUSIVE")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            stop(name, exc.start, "invalid UTF-8", "INVALID")
    crate = crate_type(files)
    crate.parse("lib.rs", ())
    require(crate.used == set(files), "unclaimed crate files")
    functions = {}
    for path, row in sorted(crate.functions.items()):
        row["calls"] = crate.edges(path, row)
        functions["::".join(path)] = row
    require(type(roots) in (tuple, list) and 0 < len(roots) <= len(functions)
            and all(type(k) is str and k in functions for k in roots)
            and len(set(roots)) == len(roots), "missing, duplicate or unknown root")
    graph = dependencies(functions)
    try:
        order, _ = incremental.dependencies(graph)
    except CycleError as exc:
        cycle = exc.args[1]
        row = functions[cycle[-1]]
        site = next(c for c in row["calls"] if c["callee"] == cycle[-2])
        stop(row["file"], site["span"][0], "recursive call graph")
    indices = {k: i for i, k in enumerate(order)}
    cost, program = {}, []
    for name in order:
        row = functions[name]
        calls = row["calls"]
        cost[name] = 1 + sum(cost[c["callee"]] for c in calls)
        if cost[name] > MAX_EXPANDED:
            stop(row["file"], row["span"][0], "expanded call limit", "INCONCLUSIVE")
        program.append(crate.encode(name, functions, indices))
    # Roots describe the requested scope. Retain the whole checked inventory
    # so disconnected items cannot disappear from the subject.
    forward = {k: {callee for _, callee in fact.edges} for k, fact in graph.items()}
    reachable = {k: sorted(indices[v] for v in incremental.closure([k], forward)) for k in roots}
    return dict(profile=crate.profile, files={k: reference("source", v) for k, v in sorted(files.items())},
                functions=functions, roots=list(roots), reachable=reachable, order=list(order), program=program)


def read_crate(folder):
    """Read a dedicated source tree only. Never follow a redirect or run Cargo."""
    files, pending = {}, [folder]
    remaining = MAX_CRATE
    directories = 0
    while pending:
        directory = pending.pop()
        directories += 1
        require(directories <= MAX_ITEMS, "too many module directories")
        require(directory.resolve() == directory and directory.is_dir(), "invalid module directory")
        for path in directory.iterdir():
            require(not path.is_symlink() and len(path.relative_to(folder).parts) <= MAX_MODULE_DEPTH + 1,
                    "invalid module path")
            if path.is_dir():
                require(len(pending) < MAX_FILES and IDENT.fullmatch(path.name), "invalid module directory")
                pending.append(path)
                continue
            require(path.suffix == ".rs" and len(files) < MAX_FILES, "unexpected crate file")
            data = storage.read_regular(path, min(remaining, r0.MAX_SOURCE), "A4 source")
            remaining -= len(data)
            require(remaining >= 0 and len(data) <= r0.MAX_SOURCE, "crate size limit")
            files[path.relative_to(folder).as_posix()] = data
    return files
