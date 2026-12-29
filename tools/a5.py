"""A5/v1 scalar signatures and ordered expression instructions on A4 modules."""

import re

from tools import a4, incremental, r0

PROFILE = "A5/v1"
TYPES = ("()", "bool", "u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "u128", "i128")
ARITY = 32
DEPTH = 64
MAX_OPS = 512
INTEGER = re.compile(r"(0|[1-9][0-9]{0,38})([ui](?:8|16|32|64|128))")
PUSH, LOAD, ADD, SUB, GREATER, SELECT, CALL, STORE = range(8)


def bounds(ty):
    if ty in ("()", "bool"):
        return 0, int(ty == "bool")
    width = int(ty[1:])
    return (0, 2**width - 1) if ty[0] == "u" else (-(2**(width - 1)), 2**(width - 1) - 1)


class Parser(a4.ModuleParser):
    def name(self):
        if self.word in TYPES:
            self.fail("scalar type used as a name", "UNSUPPORTED")
        return super().name()

    def annotation(self):
        start = self.tokens[self.index][1]
        if self.word == "(":
            self.take()
            self.take(")")
            ty = "()"
        elif self.word in TYPES:
            ty = self.take()[0]
        else:
            self.fail("expected a fixed-width integer, bool or unit", "UNSUPPORTED")
        self.annotations.append([ty, start, self.tokens[self.index - 1][2]])
        return ty

    def series(self, read):
        self.take("(")
        entries = []
        while self.word != ")":
            if len(entries) >= ARITY:
                self.fail("arity limit", "INCONCLUSIVE")
            entries.append(read(len(entries)))
            if self.word != ",":
                break
            self.take()
        self.take(")")
        return entries

    def signature(self):
        self.annotations = []

        def parameter(i):
            token = self.binding()
            self.declarations[token[0]] = (i, token)
            return token[0]

        names = self.series(parameter)
        self.inputs = [a[0] for a in self.annotations]
        if self.word == "->":
            self.take()
            self.output = self.annotation()
        else:
            self.output = "()"
        self.local_start = len(self.annotations)
        return names

    def function(self, expected=None):
        row = super().function(expected)
        return dict(row, signature=dict(parameters=self.inputs, result=self.output),
                    type_spans=self.annotations, locals=[a[0] for a in self.annotations[self.local_start:]])

    def arguments(self, depth=1):
        return self.series(lambda _: self.expr(depth + 1))

    def atom(self, depth):
        if depth > DEPTH:
            self.fail("expression depth limit", "INCONCLUSIVE")
        if self.starts_call():
            return self.call(depth)
        if self.word == "(" and self.tokens[self.index + 1][0] == ")":
            self.take()
            self.take()
            return ["literal", "()", 0]
        if self.word in ("true", "false"):
            return ["literal", "bool", int(self.take()[0] == "true")]
        if self.word == "-" or self.word[:1].isdigit():
            negative = self.word == "-"
            if negative:
                self.take()
            match = INTEGER.fullmatch(self.word)
            if not match:
                self.fail("expected an explicitly suffixed integer", "UNSUPPORTED")
            digits, ty = match.groups()
            value = int(digits) * (-1 if negative else 1)
            lo, hi = bounds(ty)
            if not lo <= value <= hi or (negative and ty.startswith("u")):
                self.fail("literal outside its type")
            self.take()
            return ["literal", ty, value]
        return super().atom(depth)

    def expr(self, depth=1):
        if depth > DEPTH:
            self.fail("expression depth limit", "INCONCLUSIVE")
        if self.word == "if":
            self.take()
            cond = self.expr(depth + 1)
            yes = self.block(depth + 1)
            self.take("else")
            return ["select", cond, yes, self.block(depth + 1)]
        left = self.arithmetic(depth)
        if self.word == ">":
            self.take()
            return ["gt", left, self.arithmetic(depth + 1)]
        return left

    def expression_tree(self):
        return self.expr()

    def tail(self):
        return ["literal", "()", 0] if self.word == "}" else self.expr()


def children(e):
    if e[0] == "call":
        return e[4:]
    return [] if e[0] in ("slot", "literal") else e[1:]


class Crate(a4.Crate):
    parser = Parser
    profile = PROFILE

    def edges(self, path, row):
        file, start = row["file"], row["span"][0]
        edges = []
        count = len(row["bindings"])

        def visit(e, depth):
            nonlocal count
            count += 1
            if depth > DEPTH or count > MAX_OPS:
                a4.stop(file, start, "expression budget", "INCONCLUSIVE")
            for arg in children(e):
                visit(arg, depth + 1)
            if e[0] == "call":
                if len(edges) >= incremental.MAX_PREMISES:
                    a4.stop(file, e[2], "call count limit", "INCONCLUSIVE")
                callee = self.resolve(path[:-1], e[1], file, e[2])
                edges.append(dict(callee=callee, span=e[2:4], arity=len(e) - 4))

        for _, value in row["bindings"]:
            visit(value, 1)
        visit(row["result"], 1)
        return edges

    def encode(self, name, functions, indices):
        row = functions[name]
        sig = row["signature"]
        inputs, output = sig["parameters"], sig["result"]
        slots = list(inputs)
        calls = iter(row["calls"])
        ops = []

        def invalid(message, pos=row["span"][0]):
            a4.stop(row["file"], pos, message, "INVALID")

        def emit(e):
            tag = e[0]
            if tag == "slot":
                slot = e[1]
                # Locals extend the front of a typed frame. Parameters retain
                # declaration order underneath the most recent local.
                index = slot + len(slots) - len(inputs) if slot < len(inputs) else len(slots) - 1 - slot
                ops.append([LOAD, index])
                return slots[slot]
            if tag == "literal":
                ty, value = e[1:]
                ops.append([PUSH, TYPES.index(ty), int(value < 0), abs(value)])
                return ty
            types = [emit(arg) for arg in children(e)]
            if tag == "call":
                edge = next(calls)
                callee = edge["callee"]
                required = functions[callee]["signature"]
                if types != required["parameters"]:
                    invalid(f"wrong arguments for {callee}", e[2])
                ops.append([CALL, indices[callee]])
                return required["result"]
            if tag == "select":
                if types[0] != "bool" or types[1] != types[2]:
                    invalid("expected bool condition and identical arm types")
                ops.append([SELECT])
                return types[1]
            if types[0] != types[1] or types[0] in ("()", "bool"):
                invalid("expected two operands of the same integer type")
            ops.append([{"add": ADD, "sub": SUB, "gt": GREATER}[tag]])
            return "bool" if tag == "gt" else types[0]

        for (_, value), ty in zip(row["bindings"], row["locals"], strict=True):
            if emit(value) != ty:
                invalid("initializer type mismatch")
            slots.append(ty)
            ops.append([STORE, TYPES.index(ty)])
        if emit(row["result"]) != output:
            invalid("return type mismatch")
        return [name, [TYPES.index(ty) for ty in (output, *inputs)], ops]


def extract(files, roots):
    return a4.extract_crate(files, roots, Crate)
