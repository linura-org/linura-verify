"""Bounded R0 source parser. Byte offsets always refer to the original input."""

from hashlib import sha256
import json
import re

from tools.repository import require

# Rust 2024 strict and reserved words that otherwise match R0's ASCII rule,
# plus the type name excluded by this profile. Weak keywords stay contextual.
EXCLUDED_NAMES = frozenset("""
    abstract as async await become box break const continue crate do dyn else enum
    extern false final fn for gen if impl in let loop macro match mod move mut
    override priv pub ref return self static struct super trait true try type
    typeof u8 unsafe unsized use virtual where while yield
""".split())


TOKEN = re.compile(rb"[ \t\n]+|\r\n|[a-zA-Z0-9_]+|->|>=|[(),:;{}=+>\-]")
NAME = re.compile(r"[a-z][a-z0-9_]*")
BYTE = re.compile(r"(0|[1-9][0-9]{0,2})u8")
MAX_SOURCE = 65536
LAYERS = {
    "L1": "required", "L2": "excluded", "L3": "excluded", "L4": "required",
    "L5": "excluded", "L6": "assumed", "L7": "excluded", "L8": "outside",
    "L9": "outside", "L10": "outside",
}


def compiler_flags(target):
    return ["--edition=2024", "--crate-type=lib", "--emit=metadata", "--target", target,
            "-C", "overflow-checks=yes", "--forbid", "unsafe_code"]


def checked_models(contract, entries):
    """The standalone consumer must enforce the same scope as the full build."""
    require(type(contract) is dict and set(contract) == {"profile", "registry_revision", "layers", "models"}
            and contract["profile"] == "arithmetic/v1" and type(contract["registry_revision"]) is int
            and contract["registry_revision"] == 2, "unsupported R0 contract")
    require(contract["layers"] == LAYERS, "R0 layer coverage changed")
    models = contract["models"]
    require(type(models) is dict and set(models) == set(entries), "unexpected R0 inventory")
    for model in models.values():
        require(type(model) is dict and set(model) == {"parameters", "bindings", "result", "witnesses"},
                "unexpected R0 model fields")
    return models


class SourceError(ValueError):
    def __init__(self, reason, start, *, kind="INVALID", entry=None):
        self.reason = reason
        self.entry = entry
        self.kind = kind
        self.offset = start
        super().__init__(f"{kind} at byte {start}: {reason}")


class Parser:
    def __init__(self, data):
        if len(data) > MAX_SOURCE:
            raise SourceError("source size limit", MAX_SOURCE, kind="INCONCLUSIVE")
        self.digest = sha256(data).hexdigest()
        self.tokens = []
        pos = 0
        while pos < len(data):
            match = TOKEN.match(data, pos)
            if not match:
                raise SourceError("outside R0 token set", pos, kind="UNSUPPORTED")
            word = match[0].decode("ascii")
            if not word.isspace():
                self.tokens.append((word, pos, match.end()))
            pos = match.end()
        self.tokens.append(("", pos, pos))
        self.index = 0
        self.declarations = {}
        self.uses = []

    @property
    def word(self):
        return self.tokens[self.index][0]

    def fail(self, reason, kind="INVALID"):
        raise SourceError(reason, self.tokens[self.index][1], kind=kind)

    def take(self, expected=None):
        token = self.tokens[self.index]
        if not token[0] or (expected is not None and token[0] != expected):
            self.fail(f"expected {expected or 'expression'}",
                      "UNSUPPORTED" if self.word == ">=" or expected == "u8" else "INVALID")
        self.index += 1
        return token

    def name(self):
        if self.word in EXCLUDED_NAMES or not NAME.fullmatch(self.word):
            self.fail("expected R0 identifier", "UNSUPPORTED")
        return self.take()

    def binding(self, local=False):
        token = self.name()
        if token[0] in self.declarations:
            raise SourceError("shadowing or duplicate parameter", token[1],
                              kind="UNSUPPORTED" if local else "INVALID")
        self.take(":")
        self.annotation()
        return token

    def annotation(self):
        self.take("u8")

    def atom(self, depth):
        if depth > 128:
            self.fail("expression depth limit", "INCONCLUSIVE")
        if self.word == "(":
            self.take()
            expr = self.expr(depth + 1)
            self.take(")")
            return expr
        match = BYTE.fullmatch(self.word)
        if match and int(match[1]) <= 255:
            self.take()
            return ["byte", int(match[1])]
        if self.word[:1].isdigit():
            self.fail("expected a canonical byte literal")
        if NAME.fullmatch(self.word) and self.tokens[self.index + 1][0] == "(":
            self.fail("function calls are outside R0", "UNSUPPORTED")
        if self.word not in self.declarations or self.word == self.entry[0]:
            self.fail("unresolved variable", "UNSUPPORTED" if self.word in EXCLUDED_NAMES else "INVALID")
        name, start, end = self.take()
        slot, declaration = self.declarations[name]
        self.uses.append((name, start, end, slot, declaration[1], declaration[2]))
        return ["slot", slot]

    def arithmetic(self, depth):
        value = self.atom(depth)
        while self.word in ("+", "-"):
            depth += 1
            op = "add" if self.take()[0] == "+" else "sub"
            value = [op, value, self.atom(depth)]
        return value

    def block(self, depth):
        self.take("{")
        value = self.expr(depth)
        self.take("}")
        return value

    def expr(self, depth=1):
        if depth > 128:
            self.fail("expression depth limit", "INCONCLUSIVE")
        if self.word != "if":
            return self.arithmetic(depth)
        self.take()
        left = self.arithmetic(depth + 1)
        self.take(">")
        right = self.arithmetic(depth + 1)
        yes = self.block(depth + 1)
        self.take("else")
        return ["if_gt", left, right, yes, self.block(depth + 1)]

    def expression_tree(self):
        # A deep parenthesized left side can acquire more nodes after the
        # closing parenthesis. Bound the final tree as well as parser recursion.
        start = self.tokens[self.index][1]
        result = self.expr()
        pending = [(result, 1)]
        while pending:
            node, depth = pending.pop()
            if depth > 128:
                raise SourceError("tree depth limit", start, kind="INCONCLUSIVE")
            if node[0] not in ("byte", "slot"):
                pending.extend((child, depth + 1) for child in node[1:])
        return result

    def unit(self, entry):
        self.take("pub")
        if not isinstance(entry, str):
            self.fail("wrong entry point")
        result = self.function(entry)
        if self.word:
            self.fail("trailing item", "UNSUPPORTED")
        return result

    def function(self, expected=None):
        """Parse one item after its visibility. Each item has a new lexical scope."""
        self.declarations = {}
        self.uses = []
        self.take("fn")
        self.entry = self.name()
        entry = self.entry[0]
        if expected is not None and entry != expected:
            raise SourceError("wrong entry point", self.entry[1])
        self.declarations[entry] = (-1, self.entry)
        params = self.signature()
        self.take("{")
        bindings = []
        while self.word == "let":
            self.take()
            token = self.binding(local=True)
            self.take("=")
            initial = self.expression_tree()
            self.take(";")
            self.declarations[token[0]] = (len(params) + len(bindings), token)
            bindings.append([token[0], initial])
        result = self.tail()
        self.take("}")
        return dict(source=self.digest, entry=entry, parameters=params, bindings=bindings,
                    result=result, declarations=list(self.declarations.values()), uses=self.uses)

    def tail(self):
        return self.expression_tree()

    def signature(self):
        self.take("(")
        params = []
        for i in range(2):
            if i:
                self.take(",")
            token = self.binding()
            self.declarations[token[0]] = (i, token)
            params.append(token[0])
        for word in (")", "->", "u8"):
            self.take(word)
        return params


def check_source(data, entry, model):
    unit = Parser(data).unit(entry)
    for field in ("parameters", "bindings", "result"):
        # Do not let Python's True == 1 or 1.0 == 1 bypass structural equality.
        if json.dumps(unit[field]) != json.dumps(model[field]):
            raise SourceError(f"model mismatch in {field}", 0)
    return unit
