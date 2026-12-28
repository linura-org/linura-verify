"""Development checks for arithmetic/v1 fixtures. No Rust parsing or proof replay."""

from copy import deepcopy
from itertools import product
from pathlib import Path
import random
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples import check_design  # noqa: E402
from tools import repository as repo  # noqa: E402
from tools.r0 import EXCLUDED_NAMES, check_source  # noqa: E402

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


def check_model(function, model):
    """Validate the fixture shape before iterating names or evaluating a term."""
    fields = {"parameters", "bindings", "result", "witnesses"}
    if not isinstance(model, dict) or set(model) != fields:
        raise ValueError("unexpected model fields")
    params = model["parameters"]
    bindings = model["bindings"]
    if not isinstance(params, list) or len(params) != 2 or not isinstance(bindings, list):
        raise ValueError("expected two parameters and an ordered binding list")

    names = set()

    def declare(name):
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise ValueError("invalid fixture name")
        if name in EXCLUDED_NAMES:
            raise ValueError("excluded fixture name")
        if name in names:
            raise ValueError("shadowing")
        names.add(name)

    declare(function)
    for name in params:
        declare(name)
    for index, binding in enumerate(bindings):
        if not isinstance(binding, list) or len(binding) != 2:
            raise ValueError("expected a binding pair")
        name, initializer = binding
        validate(initializer, 2 + index)
        declare(name)
    validate(model["result"], 2 + len(bindings))
    if model["result"][0] != "if_gt":
        raise ValueError("reference guard missing")
    witnesses = model["witnesses"]
    if not isinstance(witnesses, dict) or set(witnesses) != {"then", "else"}:
        raise ValueError("expected witnesses for both branches")
    for triple in witnesses.values():
        if not isinstance(triple, list) or len(triple) != 3:
            raise ValueError("expected witness triple")
        for value in triple:
            validate(["byte", value], 0)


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
    """Reconstruct the fixture listings, preserving the order of checked operations."""
    check_model(name, model)
    names = list(model["parameters"])
    params = ", ".join(f"{n}: u8" for n in names)
    lines = [f"pub fn {name}({params}) -> u8 {{"]

    def render(expr, indent=4, operand=False):
        op = expr[0]
        if op == "slot":
            return names[expr[1]]
        if op == "byte":
            return f"{expr[1]}u8"
        if op == "if_gt":
            _, left, right, yes, no = expr
            pad = " " * indent
            result = (
                f"if {render(left, indent, True)} > {render(right, indent, True)} {{\n"
                f"{pad}    {render(yes, indent + 4)}\n{pad}}} else {{\n"
                f"{pad}    {render(no, indent + 4)}\n{pad}}}"
            )
        else:
            symbol = {"add": "+", "sub": "-"}[op]
            result = f"{render(expr[1], indent, True)} {symbol} {render(expr[2], indent, True)}"
        return f"({result})" if operand else result

    for local, initializer in model["bindings"]:
        lines.append(f"    let {local}: u8 = {render(initializer)};")
        names.append(local)
    lines.extend([f"    {render(model['result'])}", "}"])
    return "\n".join(lines) + "\n"


class ArithmeticContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = repo.read_json(ROOT / "contracts/arithmetic-v1.json", integer_only=True)
        cls.models = cls.contract["models"]
        cls.doc = (ROOT / "docs/first-profile.md").read_text(encoding="utf-8")

    def test_profile_identity_and_layers(self):
        registry = repo.read_json(ROOT / "contracts/claims.json")
        self.assertEqual(set(self.contract), {"profile", "registry_revision", "models", "layers"})
        self.assertIs(type(self.contract["registry_revision"]), int)
        self.assertEqual(self.contract["profile"], "arithmetic/v1")
        self.assertEqual(self.contract["registry_revision"], registry["revision"])
        self.assertIsInstance(self.models, dict)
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
            expected = reference_source(name, model)
            self.assertIn(expected, blocks)
            unit = ROOT / "crates/arithmetic-fixtures/src" / f"{name}.rs"
            self.assertEqual(unit.read_bytes(), expected.encode("ascii"))
            check_source(unit.read_bytes(), name, model)

    def test_generated_source_round_trips(self):
        rng = random.Random(1743)

        def expr(size, depth):
            if not depth or rng.randrange(4) == 0:
                return rng.choice([["slot", rng.randrange(size)], ["byte", rng.randrange(256)]])
            op = rng.choice(["add", "sub", "if_gt"])
            return [op, *(expr(size, depth - 1) for _ in range(ARITY[op]))]

        for _ in range(200):
            size = rng.randrange(2, 7)
            model = dict(parameters=["x", "y"],
                         bindings=[[f"z{i}", expr(i, 2)] for i in range(2, size)],
                         result=["if_gt", *(expr(size, 3) for _ in range(4))],
                         witnesses={"then": [0, 0, 0], "else": [1, 1, 1]})
            raw = reference_source("test", model).encode("ascii")
            check_source(raw, "test", model)

    def test_both_guards_have_witnesses(self):
        for name, model in self.models.items():
            check_model(name, model)
            for branch, (a, b, expected) in model["witnesses"].items():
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
            check_model(name, model)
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

    def test_grouping_preserves_checked_arithmetic(self):
        # Flattening the first form into the second introduces an underflow.
        model = deepcopy(self.models["remaining"])
        a, b, c = ["byte", 5], ["byte", 7], ["byte", 3]
        model["result"][4] = ["sub", a, ["sub", b, c]]
        self.assertIn("5u8 - (7u8 - 3u8)", reference_source("remaining", model))
        self.assertEqual(evaluate(model["result"], [0, 0]), 1)
        model["result"][4] = ["sub", ["sub", a, b], c]
        self.assertIn("(5u8 - 7u8) - 3u8", reference_source("remaining", model))
        with self.assertRaisesRegex(ArithmeticError, "underflow"):
            evaluate(model["result"], [0, 0])

    def test_conditional_as_operand(self):
        model = deepcopy(self.models["remaining"])
        nested = deepcopy(model["result"])
        model["result"][4] = ["add", ["byte", 1], nested]
        self.assertIn("1u8 + (if debit > balance", reference_source("remaining", model))
        self.assertEqual(evaluate(model["result"], [5, 2]), 4)

    def test_guard_mutation_reproduces_counterexample(self):
        model = deepcopy(self.models["credit"])
        model["result"][2] = ["add", ["slot", 2], ["byte", 1]]
        check_model("credit", model)
        with self.assertRaisesRegex(ArithmeticError, "overflow"):
            evaluate(model["result"], bind(model, 0, 0))

    def test_malformed_fixtures(self):
        for field, malformed in (
            ("parameters", {"used": 1, "amount": 0}),
            ("parameters", "ab"),
            ("parameters", ["credit", "amount"]),
            ("parameters", ["used", 1]),
            ("bindings", {}),
            ("bindings", [["room"]]),
            ("bindings", [["2bad", ["byte", 0]]]),
            ("witnesses", {"then": [0, 0, 0]}),
            ("witnesses", {"then": [254, 2, True], "else": [0, 0, 0]}),
            ("result", ["byte", 255]),
        ):
            model = deepcopy(self.models["credit"])
            model[field] = malformed
            with self.subTest(field=field, value=malformed), self.assertRaises(ValueError):
                check_model("credit", model)

    def test_fixture_names(self):
        model = deepcopy(self.models["credit"])
        for reserved in ("u8", "else", "gen", "async", "try"):
            model["parameters"][0] = reserved
            with self.subTest(reserved=reserved), self.assertRaisesRegex(ValueError, "excluded"):
                check_model("credit", model)
        model["parameters"][0] = "union"
        check_model("credit", model)

    def test_scope_and_shadowing(self):
        for name, index in (("room", 2), ("room", 3), ("used", 0)):
            model = deepcopy(self.models["credit"])
            model["bindings"] = [[name, ["slot", index]]]
            with self.subTest(name=name, index=index), self.assertRaises(ValueError):
                check_model("credit", model)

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
        check_model("remaining", model)
        with self.assertRaisesRegex(ArithmeticError, "underflow"):
            bind(model, 0, 1)
