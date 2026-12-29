"""Typed signatures must bind every argument, local, operation and return."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a4, a5, a5_checks, evidence, native, r0  # noqa: E402


def extract(text, root="f"):
    return a5.extract({"lib.rs": text.encode("ascii")}, [root])


class ScalarSignatures(unittest.TestCase):
    def test_full_range_and_adjacent_failures(self):
        for bits in (8, 16, 32, 64, 128):
            for prefix in ("u", "i"):
                ty = f"{prefix}{bits}"
                lo, hi = a5.bounds(ty)
                self.assertEqual(hi - lo + 1, 1 << bits)
                self.assertEqual(lo, -(1 << (bits - 1)) if prefix == "i" else 0)
                for value in (lo, hi):
                    row = extract(f"fn f()->{ty} {{ {value}{ty} }}")["program"][0]
                    code = a5.TYPES.index(ty)
                    self.assertEqual(row, ["f", [code], [[a5.PUSH, code, int(value < 0), abs(value)]]])
                for value in (lo - 1, hi + 1):
                    with self.assertRaises(r0.SourceError):
                        extract(f"fn f()->{ty} {{ {value}{ty} }}")

    def test_heterogeneous_arguments_across_modules(self):
        data = {"lib.rs": b"mod m; fn f(x:i32,b:bool)->i32{let t:()=m::idle();m::pick(t,b,x,x-1i32)}",
                "m.rs": b"pub fn idle(){} pub fn pick(t:(),b:bool,x:i32,y:i32)->i32{if b{x}else{y}}"}
        graph = a5.extract(data, ["f"])
        self.assertEqual(graph["order"], ["m::idle", "m::pick", "f"])
        self.assertEqual(graph["functions"]["f"]["locals"], ["()"])
        self.assertEqual(graph["program"][-1], ["f", [7, 7, 1],
                         [[6, 0], [7, 0], [1, 0], [1, 2], [1, 1], [1, 1], [0, 7, 0, 1], [3], [6, 1]]])
        self.assertEqual([s["arity"] for s in graph["functions"]["f"]["calls"]], [0, 4])
        for ty, start, end in graph["functions"]["f"]["type_spans"]:
            self.assertEqual(data["lib.rs"][start:end], ty.encode())

    def test_arity_and_lexical_frame(self):
        for size in (1, 2, 3, 8, 32, 33):
            params = ",".join(f"p{i}:bool" for i in range(size))
            source = f"fn f({params},)->bool{{let a:bool=p0;let b:bool=p{size-1};if b{{p0}}else{{a}}}}"
            if size > a5.ARITY:
                with self.assertRaisesRegex(ValueError, "INCONCLUSIVE"):
                    extract(source)
                continue
            name, sig, ops = extract(source)["program"][0]
            self.assertEqual((name, sig), ("f", [1] * (size + 1)))
            self.assertEqual(ops, [[1, 0], [7, 1], [1, size], [7, 1], [1, 0], [1, 2], [1, 1], [5]])

    def test_call_arity_and_instruction_budgets(self):
        for size in range(33):
            types = [a5.TYPES[i % len(a5.TYPES)] for i in range(size)]
            params = ",".join(f"p{i}:{ty}" for i, ty in enumerate(types))
            args = ",".join(f"p{i}" for i in reversed(range(size)))
            target = ",".join(f"p{i}:{ty}" for i, ty in enumerate(reversed(types)))
            program = extract(f"fn g({target}){{}} fn f({params}){{g({args})}}")["program"]
            self.assertEqual(program[-1][-1], [[1, i] for i in reversed(range(size))] + [[6, 0]])
        with self.assertRaisesRegex(r0.SourceError, "arity limit"):
            extract("fn g(){} fn f(){g(" + "()," * 33 + ")}")
        body = "".join(f"let a{i}:()=();" for i in range(255))
        self.assertEqual(len(extract("fn f(){" + body + "}")["program"][0][-1]), 511)
        with self.assertRaisesRegex(r0.SourceError, "expression budget"):
            extract("fn f(){" + body + "let extra:()=();}")
        with self.assertRaisesRegex(r0.SourceError, "nested call limit"):
            extract("fn g(x:()){} fn f(){" + "g(" * 33 + "()" + ")" * 33 + "}")

    def test_no_implicit_coercions_or_unchecked_branches(self):
        for expr in ("x + y", "flag + flag", "x > flag", "if x {x} else {x}", "if true {x} else {y}",
                     "if true {x} else {g(y,flag)}", "g(flag,x)", "g(x)", "g(x,flag,x)", "g(x,1u8)",
                     "let a:u32=x; x", "let a:i32=y; x", "let a:i32=x; let a:i32=x; a",
                     "y", "flag", "x + 1", "-0u8", "false", "()", "unknown(x)", "f(x,y,flag)"):
            with self.subTest(expr=expr), self.assertRaises(r0.SourceError):
                extract("fn g(n:i32,b:bool)->i32{n} fn f(x:i32,y:u32,flag:bool)->i32{" + expr + "}")
        for ty in ("usize", "isize", "f64", "u256", "char", "&u32", "[i8;2]"):
            with self.assertRaisesRegex(r0.SourceError, "UNSUPPORTED"):
                extract(f"fn f(x:{ty})->{ty}{{x}}")

    def test_existing_byte_graph_has_identical_resolution(self):
        files = a4.read_crate(native.ROOT / "profiles/a4")
        old, new = (profile.extract(files, ["twice"]) for profile in (a4, a5))
        for key in ("files", "roots", "order", "reachable"):
            self.assertEqual(old[key], new[key])
        for name, row in old["functions"].items():
            typed = new["functions"][name]
            for key in ("entry", "source", "declarations", "uses", "file", "span", "parameters", "public"):
                self.assertEqual(row[key], typed[key])
            self.assertEqual(typed["signature"], dict(parameters=["u8", "u8"], result="u8"))
            for call, edge in zip(row["calls"], typed["calls"], strict=True):
                self.assertEqual(edge, dict(callee=call["callee"], span=call["span"], arity=2))

    def test_default_remains_a4(self):
        folder = native.ROOT / "profiles/a5"
        command = [sys.executable, "-I", "-B", native.ROOT / "tools/extract.py", folder, "--entry", "minimum"]
        old = subprocess.run(command, capture_output=True)
        self.assertNotEqual(old.returncode, 0)
        self.assertFalse(old.stdout)
        checked = subprocess.run([*command, "--profile", "a5"], capture_output=True, check=True)
        expected = a5.extract(a4.read_crate(folder), ["minimum"])
        self.assertEqual(checked.stdout, evidence.canonical(expected))
        self.assertEqual(expected["profile"], "A5/v1")

    def test_signature_and_case_inventory(self):
        plan = a5.extract(a4.read_crate(native.ROOT / "profiles/a5"), list(a5_checks.SPEC))
        a5_checks.signature_check(plan)
        changed = deepcopy(plan)
        changed["functions"]["select"]["signature"]["parameters"].reverse()
        with self.assertRaises(ValueError):
            a5_checks.signature_check(changed)
        grids, full = a5_checks.grids(plan["order"])
        self.assertEqual(set(full), {"idle", "ceiling", "minimum", "reflect", "advance", "below"})
        expected, faults = a5_checks.oracle(plan["order"], grids)
        self.assertEqual(expected.count(b"\n"), 264662)
        self.assertEqual(faults, {"overflow": 12, "underflow": 18})
        rows = plan["program"]
        controls = list(a5_checks.controls(rows))
        self.assertEqual(len(controls), 12)
        self.assertEqual(len({evidence.canonical(row) for _, row in controls}), 12)
        for _, submitted in controls:
            self.assertNotEqual(submitted, rows)
