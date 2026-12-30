"""Guarded returns stay local to each typed frame. Every path remains checked."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a4, a5, a5_checks, a6, a6_checks, evidence, native, r0  # noqa: E402


def extract(body, result="u8"):
    text = "fn start(x:u8,flag:bool)->" + result + "{" + body + "}"
    return a6.extract({"lib.rs": text.encode()}, ["start"])


class GuardedReturns(unittest.TestCase):
    def test_return_steps_separate_guard_values_and_fallthrough(self):
        plan = extract("let v:u8=x+1u8; if flag{return v;} if v>x{return x;} if flag{x}else{v}")
        _, sig, steps, tail = plan["program"][0]
        self.assertEqual(sig, [2, 2, 1])
        self.assertEqual(steps, [
            [2, [[1, 0], [0, 2, 0, 1], [2]], []],
            [12, [[1, 2]], [[1, 0]]],
            [12, [[1, 0], [1, 1], [4]], [[1, 1]]],
        ])
        self.assertEqual(tail, [[1, 2], [1, 1], [1, 0], [5]])
        self.assertEqual(len(plan["functions"]["start"]["guards"]), 2)

    def test_calls_in_every_position_and_exact_spans(self):
        files = {"lib.rs": b"mod cases; fn start(x:i32)->i32 { if cases::test(x) { return cases::neg(x); } cases::tail(x) }",
                 "cases.rs": b"pub fn test(x:i32)->bool{x>0i32} pub fn neg(x:i32)->i32{0i32-x} pub fn tail(x:i32)->i32{x}"}
        plan = a6.extract(files, ["start"])
        row = plan["functions"]["start"]
        self.assertEqual([edge["callee"] for edge in row["calls"]], ["cases::test", "cases::neg", "cases::tail"])
        self.assertEqual(files["lib.rs"][slice(*row["guards"][0])], b"if cases::test(x) { return cases::neg(x); }")
        self.assertEqual(set(plan["reachable"]["start"]), set(range(4)))
        with self.assertRaises(r0.SourceError):
            a5.extract(files, ["start"])

    def test_unreachable_branches_and_fallthrough_still_require_valid_types_and_calls(self):
        for body in ("if x{return x;} x", "if false{return true;} x", "if true{return x;} false",
                     "if true{return x;} missing(x)", "if false{return start(x,flag);} x",
                     "if flag{return x;}", "if flag{return;} x", "if flag{return x} x", "return x; x",
                     "if flag{return x;} else {x}", "if flag{return x;} let y:u8=x; y"):
            with self.subTest(body=body), self.assertRaises(r0.SourceError):
                extract(body)
        self.assertEqual(extract("if flag{return;}", "()")["program"][0][-1], [[0, 0, 0, 0]])

    def test_guard_count_is_bounded_even_for_constant_tests(self):
        body = "if false{return x;}" * a6.MAX_GUARDS
        self.assertEqual(len(extract(body + "return x;")["program"][0][2]), a6.MAX_GUARDS)
        with self.assertRaisesRegex(r0.SourceError, "INCONCLUSIVE.*guard limit"):
            extract(body + "if flag{return x;} x")

    def test_all_scalar_signatures_keep_width_and_order(self):
        for tag, ty in enumerate(a5.TYPES):
            with self.subTest(ty=ty):
                data = f"fn f(a:{ty},b:{ty},c:bool)->{ty}{{if c{{return b;}} a}}".encode()
                row = a6.extract({"lib.rs": data}, ["f"])["program"][0]
                self.assertEqual(row, ["f", [tag, tag, tag, 1], [[12, [[1, 2]], [[1, 1]]]], [[1, 0]]])

    def test_opt_in_and_structured_error(self):
        command = [sys.executable, "-I", "-B", native.ROOT / "tools/extract.py", "--entry", "linked"]
        folder = native.ROOT / "profiles/a6"
        proc = subprocess.run([*command, folder, "--profile", "a6"], capture_output=True, check=True)
        self.assertEqual(proc.stdout, evidence.canonical(a6.extract(a4.read_crate(folder), ["linked"])))
        for profile in ("a4", "a5"):
            proc = subprocess.run([*command, folder, "--profile", profile], capture_output=True)
            self.assertEqual((proc.returncode, proc.stdout), (1, b""))
        with TemporaryDirectory() as tmp:
            data = b"fn linked(x:bool)->bool{if x{return missing(x);} false}"
            (Path(tmp) / "lib.rs").write_bytes(data)
            proc = subprocess.run([*command, tmp, "--profile", "a6", "--diagnostics", "json"], capture_output=True)
            self.assertEqual((proc.returncode, proc.stdout), (1, b""))
            row = json.loads(proc.stderr)
            self.assertEqual((row["profile"], row["reason"], row["offset"]),
                             ("A6/v1", "UNSUPPORTED", data.index(b"missing")))

    def test_reviewed_grid_and_controls(self):
        spec = a6_checks.SPEC
        plan = a6.extract(a4.read_crate(native.ROOT / "profiles/a6"), list(spec))
        a5_checks.signature_check(plan, spec)
        cases, exhaustive = a5_checks.grids(plan["order"], spec)
        self.assertEqual(set(exhaustive), set(spec))
        values, faults = a5_checks.oracle(plan["order"], cases, spec)
        self.assertEqual(values.count(b"\n"), 67074)
        self.assertEqual(faults, {"overflow": 5, "underflow": 1})
        original = deepcopy(plan["program"])
        pairs = list(a6_checks.controls(plan["program"]))
        self.assertEqual(plan["program"], original)
        self.assertEqual(len({evidence.canonical(b) for _, b in pairs}), 9)
        self.assertTrue(all(b != original for _, b in pairs))
        self.assertEqual(sum(a == b for a, b in pairs), 7)

    def test_no_partial_inventory_or_unapproved_axioms(self):
        rows = [["tick", [0], [], [[0, 0, 0, 0]]]]
        with TemporaryDirectory() as tmp, patch.object(a6_checks, "controls", return_value=[]):
            for bad in (dict(entries=True, axioms=[]), dict(entries=0, axioms=[]),
                        dict(entries=1, axioms=["sorryAx"]), dict(entries=1, axioms=[], extra=[])):
                with patch.object(a6_checks.a1, "replay_packet", return_value=bad), self.assertRaises(ValueError):
                    a6_checks.audit(Path(tmp), None, rows)
