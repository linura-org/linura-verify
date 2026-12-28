"""Check raw source, closed grammar, name resolution, and exact correspondence."""

from copy import deepcopy
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import r0, repository  # noqa: E402


def unit(expr, bindings=b""):
    return b"pub fn test(x:u8,y:u8)->u8{" + bindings + expr + b"}"


def parse(data):
    return r0.Parser(data).unit("test")


class SourceTests(unittest.TestCase):
    def test_exact_bytes_and_spans(self):
        raw = b"\r\n" + unit(b"z - y", b"let z:u8 = x + y;\r\n\t")
        parsed = parse(raw)
        normalized = parse(raw.replace(b"\r\n", b"\n"))
        self.assertNotEqual(parsed["source"], normalized["source"])
        self.assertEqual(parsed["result"], normalized["result"])
        self.assertEqual([slot for _, _, _, slot, _, _ in parsed["uses"]], [0, 1, 2, 1])
        for name, start, end, _, decl, limit in parsed["uses"]:
            self.assertEqual(raw[start:end], name.encode())
            self.assertEqual(raw[decl:limit], raw[start:end])
            self.assertLess(limit, start)
            self.assertEqual(decl, raw.index(name.encode() + b":"))

    def test_mutated_source_locations(self):
        # A mutation can remain legal R0. Check span consistency in either case.
        rng = random.Random(827)
        alphabet = b"abcdefgh0123456789>=-+x ()\t;{}\r\n"
        for entry in ("credit", "remaining"):
            original = (ROOT / "crates/arithmetic-fixtures/src" / f"{entry}.rs").read_bytes()
            for _ in range(6000):
                pos = rng.randrange(len(original) + 1)
                end = pos + rng.randrange(6)
                edit = bytes(rng.choice(alphabet) for _ in range(rng.randrange(5)))
                data = original[:pos] + edit + original[end:]
                try:
                    parsed = r0.Parser(data).unit(entry)
                except r0.SourceError as exc:
                    self.assertTrue(0 <= exc.offset <= len(data), data)
                    continue
                for name, start, stop, slot, decl, limit in parsed["uses"]:
                    self.assertEqual(data[start:stop], name.encode(), data)
                    self.assertEqual(parsed["declarations"][slot + 1], (slot, (name, decl, limit)), data)
                    self.assertEqual(data[decl:limit], name.encode(), data)
                    self.assertLess(limit, start, data)

    def test_precedence_and_grouping(self):
        leaf = ["slot", 0]
        self.assertEqual(parse(unit(b"x-7u8+3u8"))["result"],
                         ["add", ["sub", leaf, ["byte", 7]], ["byte", 3]])
        self.assertEqual(parse(unit(b"x-(7u8-3u8)"))["result"],
                         ["sub", leaf, ["sub", ["byte", 7], ["byte", 3]]])
        self.assertEqual(parse(unit(b"(if x>y{0u8}else{255u8})-y"))["result"][1][0], "if_gt")

    def test_closed_syntax_and_full_consumption(self):
        valid = unit(b"x")
        for data in (valid + valid, valid + b" // comment", b"#[cfg(test)]" + valid,
                     b"\xef\xbb\xbf" + valid, valid + b"\r", unit(b"x!()"), unit(b"x * y"),
                     unit(b"if x>=y{0u8}else{x}"), valid.replace(b":u8", b":u16"),
                     unit(b"z", b"let x:u8=y;let z:u8=x;")):
            with self.subTest(data=data), self.assertRaises(r0.SourceError) as exc:
                parse(data)
            self.assertEqual(exc.exception.kind, "UNSUPPORTED")
            self.assertLessEqual(exc.exception.offset, len(data))

    def test_calls_are_unsupported_but_unbound_variables_are_invalid(self):
        for expr, expected in ((b"helper(x)", "UNSUPPORTED"), (b"x(y)", "UNSUPPORTED"),
                               (b"helper", "INVALID")):
            src = unit(expr)
            with self.subTest(expr=expr), self.assertRaises(r0.SourceError) as exc:
                parse(src)
            self.assertEqual(exc.exception.kind, expected)
            self.assertEqual(exc.exception.offset, src.index(b"{") + 1)

    def test_bad_words_or_unreachable_uses(self):
        for expr in (b"256u8", b"01u8", b"1u8x", b"1_u8", b"0xffu8", b"1 u8", b"0u8 1u8",
                     b"x y", b"if 0u8>255u8{missing}else{y}", b"x+", b"test", b"x(y)"):
            with self.subTest(expr=expr), self.assertRaises(r0.SourceError):
                parse(unit(expr))
        for data in (unit(b"x", b"let z:u8=z;"), unit(b"x", b"let z:u8=w;let w:u8=x;"),
                     unit(b"x").replace(b"y:", b"x:"), unit(b"x").replace(b"->", b"- >"),
                     unit(b"x").replace(b"pub fn", b"pubfn"), unit(b"x", b"let gen:u8=x;")):
            with self.subTest(data=data), self.assertRaises(r0.SourceError):
                parse(data)

    def test_input_limits_do_not_silently_truncate(self):
        for data in (unit(b"x") + b" " * r0.MAX_SOURCE, unit(b"(" * 130 + b"x" + b")" * 130),
                     unit(b"x" + b"+x" * 130), unit(b"(x" + b"+x" * 90 + b")" + b"+x" * 90)):
            with self.subTest(size=len(data)), self.assertRaises(r0.SourceError) as exc:
                parse(data)
            self.assertEqual(exc.exception.kind, "INCONCLUSIVE")

    def test_structural_map_is_required_even_for_equal_outputs(self):
        models = repository.read_json(ROOT / "contracts/arithmetic-v1.json")["models"]
        data = (ROOT / "crates/arithmetic-fixtures/src/credit.rs").read_bytes()
        original = models["credit"]
        r0.check_source(data, "credit", original)
        for change in ("swap", "branch", "guard", "parameter", "unused", "boolean"):
            model = deepcopy(original)
            if change == "swap":
                model["result"][4][1:] = reversed(model["result"][4][1:])
            if change == "branch":
                model["result"][3:] = reversed(model["result"][3:])
            if change == "guard":
                model["result"][2] = ["slot", 0]
            if change == "parameter":
                model["parameters"].reverse()
            if change == "boolean":
                model["result"][1][1] = True
            if change == "unused":
                model["bindings"].append(["unused", ["byte", 0]])
            with self.subTest(change=change), self.assertRaisesRegex(r0.SourceError, "model mismatch"):
                r0.check_source(data, "credit", model)
