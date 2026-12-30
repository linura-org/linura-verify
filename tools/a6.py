"""Structured early returns with A5 expressions, frames and direct calls."""

from tools import a4, a5
from tools.repository import require

PROFILE = "A6/v1"
MAX_GUARDS = 32
GUARD = len(a5.TYPES)


class Parser(a5.Parser):
    def function(self, expected=None):
        self.guards = []
        return dict(super().function(expected), guards=self.guards)

    def returned(self):
        self.take("return")
        value = ["literal", "()", 0] if self.word == ";" else self.expr()
        self.take(";")
        return value

    def tail(self):
        # A guard and a final if-expression share their prefix. Parse it once.
        guards = []
        while self.word == "if":
            start = self.take()[1]
            cond = self.expr(2)
            self.take("{")
            if self.word != "return":
                yes = self.expr(2)
                self.take("}")
                self.take("else")
                tail = ["select", cond, yes, self.block(2)]
                break
            if len(guards) >= MAX_GUARDS:
                self.fail("guard limit", "INCONCLUSIVE")
            value = self.returned()
            end = self.take("}")[2]
            self.guards.append([start, end])
            guards.append((cond, value))
        else:
            tail = self.returned() if self.word == "return" else super().tail()
        # Borrow the A5 call resolver, type checks and budgets for every path.
        for cond, value in reversed(guards):
            tail = ["select", cond, value, tail]
        return tail


def size(expr):
    """Each A5 expression node contributes exactly one postfix instruction."""
    return 1 + sum(size(child) for child in a5.children(expr))


class Crate(a5.Crate):
    parser = Parser
    profile = PROFILE

    def encode(self, name, functions, indices):
        row = functions[name]
        _, signature, ops = super().encode(name, functions, indices)
        cursor = 0

        def segment(expr):
            nonlocal cursor
            start = cursor
            cursor += size(expr)
            return ops[start:cursor]

        steps = []
        for _, init in row["bindings"]:
            value = segment(init)
            store, ty = ops[cursor]
            require(store == a5.STORE, "misaligned A6 binding")
            steps.append([ty, value, []])
            cursor += 1
        tail = row["result"]
        for _ in row["guards"]:
            _, cond, value, tail = tail
            steps.append([GUARD, segment(cond), segment(value)])
        result = segment(tail)
        require(ops[cursor:] == [[a5.SELECT]] * len(row["guards"]), "misaligned A6 guards")
        return [name, signature, steps, result]


def extract(files, roots):
    return a4.extract_crate(files, roots, Crate)
