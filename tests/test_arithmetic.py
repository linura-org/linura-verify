"""Development checks for arithmetic/v1 fixtures. No Rust parsing or proof replay."""

from copy import deepcopy
from itertools import product
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples import check_design  # noqa: E402
from tools import repository as repo  # noqa: E402

ARITY = {"byte": 1, "slot": 1, "add": 2, "sub": 2, "if_gt": 4}


def validate(expr, size):
    """Check the entire tree, including unselected branches, before evaluation."""
    if not isinstance(expr, list) or not expr or not isinstance(expr[0], str):
        raise ValueError("expected tagged array")
    op = expr[0]
    if op not in ARITY or len(expr) != ARITY[op] + 1:
        raise ValueError("unknown constructor or wrong arity")
    if op in ("byte", "slot"):
        limit = size if op == "slot" else 256
        if type(expr[1]) is not int or not 0 <= expr[1] < limit:
            raise ValueError(f"invalid {op}")
    else:
        for child in expr[1:]:
            validate(child, size)


def check_model(model):
    if set(model) != {"parameters", "bindings", "result", "witnesses"}:
        raise ValueError("unexpected model fields")
    names = list(model["parameters"])
    if len(names) != 2 or names[0] == names[1]:
        raise ValueError("expected two distinct parameters")
    for name, initializer in model["bindings"]:
        if name in names:
            raise ValueError("shadowing")
        validate(initializer, len(names))
        names.append(name)
    validate(model["result"], len(names))


def evaluate(expr, slots):
    """Small test oracle for well-formed model expressions."""
    op = expr[0]
    if op == "byte":
        return expr[1]
    if op == "slot":
        return slots[expr[1]]
    left = evaluate(expr[1], slots)
    right = evaluate(expr[2], slots)
    if op == "if_gt":
        return evaluate(expr[3] if left > right else expr[4], slots)
    if op == "add":
        if left + right > 255:
            raise ArithmeticError("overflow")
        return left + right
    if op == "sub":
        if left < right:
            raise ArithmeticError("underflow")
        return left - right
    raise ValueError(op)


def bind(model, a, b):
    slots = [a, b]
    for _, initializer in model["bindings"]:
        slots.append(evaluate(initializer, slots))
    return slots


def reference_source(name, model):
    """Render just the two reference shapes for byte comparison with the docs."""
    names = list(model["parameters"])
    params = ", ".join(f"{n}: u8" for n in names)
    lines = [f"pub fn {name}({params}) -> u8 {{"]

    def render(expr):
        op = expr[0]
        if op == "slot":
            return names[expr[1]]
        if op == "byte":
            return f"{expr[1]}u8"
        symbol = {"add": "+", "sub": "-"}[op]
        return f"{render(expr[1])} {symbol} {render(expr[2])}"

    for local, initializer in model["bindings"]:
        lines.append(f"    let {local}: u8 = {render(initializer)};")
        names.append(local)
    op, left, right, yes, no = model["result"]
    if op != "if_gt":
        raise ValueError("reference guard missing")
    lines.extend([f"    if {render(left)} > {render(right)} {{",
                  f"        {render(yes)}", "    } else {", f"        {render(no)}",
                  "    }", "}"])
    return "\n".join(lines) + "\n"


class ArithmeticContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = repo.read_json(ROOT / "contracts/arithmetic-v1.json")
        cls.models = cls.contract["models"]
        cls.doc = (ROOT / "docs/first-profile.md").read_text(encoding="utf-8")

    def test_profile_identity_and_layers(self):
        registry = repo.read_json(ROOT / "contracts/claims.json")
        self.assertEqual(set(self.contract), {"profile", "registry_revision", "models", "layers"})
        self.assertIs(type(self.contract["registry_revision"]), int)
        self.assertEqual(self.contract["profile"], "arithmetic/v1")
        self.assertEqual(self.contract["registry_revision"], registry["revision"])
        self.assertCountEqual(self.models, registry["functions"])
        rows = re.findall(r"^\| (L\d+) \| (\w+) \|", self.doc, re.M)
        self.assertEqual(len(rows), 10)
        self.assertEqual(dict(rows), self.contract["layers"])
        self.assertEqual([dict(rows)[f"L{i}"] for i in range(1, 11)], [
            "required", "excluded", "excluded", "required", "excluded",
            "assumed", "excluded", "outside", "outside", "outside",
        ])

    def test_reference_source_bindings(self):
        blocks = re.findall(r"^```rust\n(.*?)^```", self.doc, re.M | re.S)
        self.assertEqual(len(blocks), 2)
        for name, model in self.models.items():
            check_model(model)
            self.assertIn(reference_source(name, model), blocks)

    def test_both_guards_have_witnesses(self):
        for model in self.models.values():
            check_model(model)
            self.assertEqual(set(model["witnesses"]), {"then", "else"})
            for branch, (a, b, expected) in model["witnesses"].items():
                for value in (a, b, expected):
                    validate(["byte", value], 0)
                slots = bind(model, a, b)
                expr = model["result"]
                taken = evaluate(expr[1], slots) > evaluate(expr[2], slots)
                self.assertEqual(taken, branch == "then")
                self.assertEqual(evaluate(expr, slots), expected)

    def test_entire_byte_domain(self):
        # Reuse the independently tested Python examples as differential oracles.
        for name, reference in (("credit", check_design.credit),
                                ("remaining", check_design.remaining)):
            model = self.models[name]
            check_model(model)
            for a, b in product(range(256), repeat=2):
                value = evaluate(model["result"], bind(model, a, b))
                if value != reference(a, b):
                    self.fail(f"{name}({a}, {b}) produced {value}")

    def test_reversed_credit_bindings_change_source(self):
        model = deepcopy(self.models["credit"])
        original = reference_source("credit", model)
        model["result"][4] = ["add", ["slot", 1], ["slot", 0]]
        self.assertNotEqual(original, reference_source("credit", model))
        self.assertEqual(evaluate(model["result"], bind(model, 3, 5)), 8)

    def test_guard_mutation_reproduces_counterexample(self):
        model = deepcopy(self.models["credit"])
        model["result"][2] = ["add", ["slot", 2], ["byte", 1]]
        check_model(model)
        with self.assertRaisesRegex(ArithmeticError, "overflow"):
            evaluate(model["result"], bind(model, 0, 0))

    def test_scope_and_shadowing(self):
        for name, index in (("room", 2), ("room", 3), ("used", 0)):
            model = deepcopy(self.models["credit"])
            model["bindings"] = [[name, ["slot", index]]]
            with self.subTest(name=name, index=index), self.assertRaises(ValueError):
                check_model(model)

    def test_invalid_nodes(self):
        for expr in ([], ["byte", True], ["byte", 1.0], ["byte", -1], ["byte", 256],
                     ["slot", -1], ["slot", False], ["mul", 1, 2], ["sub", ["byte", 1]],
                     ["if_gt", ["byte", 1], ["byte", 0], ["byte", 1], ["slot", 2]]):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                validate(expr, 2)

    def test_evaluation_order(self):
        zero, one, maximum = ["byte", 0], ["byte", 1], ["byte", 255]
        overflow = ["add", maximum, one]
        underflow = ["sub", zero, one]
        for expr, error in ((["sub", overflow, one], "overflow"),
                            (["add", underflow, overflow], "underflow"),
                            (["add", overflow, underflow], "overflow"),
                            (["if_gt", overflow, zero, one, one], "overflow")):
            validate(expr, 0)
            with self.assertRaisesRegex(ArithmeticError, error):
                evaluate(expr, [])
        for expr in (["if_gt", one, zero, one, underflow],
                     ["if_gt", zero, zero, overflow, one]):
            validate(expr, 0)
            self.assertEqual(evaluate(expr, []), 1)

    def test_unused_initializer_still_fails(self):
        model = deepcopy(self.models["remaining"])
        model["bindings"] = [["unused", ["sub", ["slot", 0], ["slot", 1]]]]
        check_model(model)
        with self.assertRaisesRegex(ArithmeticError, "underflow"):
            bind(model, 0, 1)
