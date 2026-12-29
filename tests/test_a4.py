"""Closed source scope, deterministic call resolution and indexed lowering."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a4, a4_checks, evidence, incremental, native, r0  # noqa: E402


def fn(name, body):
    return f"pub fn {name}(a:u8,b:u8)->u8 {{ {body} }}\n".encode()


def plan(data, *roots):
    return a4.extract({"lib.rs": data}, roots or ("start",))


class Extraction(unittest.TestCase):
    def setUp(self):
        self.folder = native.ROOT / "profiles/a4"
        self.files = a4.read_crate(self.folder)

    def test_exact_spans_and_order_independent_of_file_enumeration(self):
        result = a4.extract(self.files, a4_checks.ROOTS)
        other = a4.extract(dict(reversed(list(self.files.items()))), a4_checks.ROOTS)
        self.assertEqual(evidence.canonical(result), evidence.canonical(other))
        self.assertEqual(set(result["functions"]), set(a4_checks.SPEC))
        self.assertEqual(result["roots"], list(a4_checks.ROOTS))
        self.assertEqual(result["reachable"], {"twice": [0, 1, 2, 3], "backward::pair": [0, 1, 2, 3, 4]})
        for name, row in result["functions"].items():
            source = self.files[row["file"]]
            self.assertIn(("fn " + row["entry"] + "(").encode(), source[slice(*row["span"])])
            for word, start, end, _, left, right in row["uses"]:
                self.assertEqual(source[start:end], word.encode())
                self.assertEqual(source[left:right], word.encode())
            for site in row["calls"]:
                self.assertLess(result["order"].index(site["callee"]), result["order"].index(name))
        self.assertEqual([self.files["lib.rs"][slice(*c["span"])] for c in result["functions"]["toward"]["calls"]],
                         [b"crate::forward::shift", b"backward::shift"])
        _, reverse = incremental.dependencies(a4.dependencies(result["functions"]))
        self.assertEqual(incremental.closure(["toward"], reverse), {"toward", "twice", "backward::pair"})

    def test_nested_calls_evaluate_left_to_right_and_remap_locals(self):
        data = fn("start", "let v:u8=leaf(leaf(b,a),leaf(a,a)); leaf(v,v)") + fn("leaf", "a-b")
        row = plan(data)["program"][-1]
        self.assertEqual(row, ["start", [[0, 1, 0], [0, 0, 0], [0, 2, 3], [0, 4, 4]]])

    def test_private_module_resolution_and_mod_rs(self):
        data = {"lib.rs": b"mod two;" + fn("start", "two::entry(a,b)"),
                "two/mod.rs": b"mod inner;" + fn("entry", "inner::choose(a,b)"),
                "two/inner.rs": fn("choose", "let tmp:u8=a; if tmp>b {tmp} else {b}")}
        result = a4.extract(data, ["start"])
        self.assertEqual(result["order"], ["two::inner::choose", "two::entry", "start"])
        for other in (dict(data, **{"two.rs": b" "}), dict(data, **{"unused.rs": b" "}),
                      dict(data, **{"two/inner.rs": data["two/inner.rs"].replace(b"pub ", b"")}),
                      {"lib.rs": data["lib.rs"]}, dict(data, **{"../inner.rs": b"fn"})):
            with self.assertRaises(ValueError):
                a4.extract(other, ["start"])

    def test_comments_and_unrelated_source_are_bound(self):
        left = fn("start", "b") + fn("unused", "a")
        right = b"/* a /* fn fake */ b */ // hidden\r\n" + left
        a, b = plan(left), plan(right)
        self.assertEqual(a["program"], b["program"])
        self.assertEqual(a["reachable"], {"start": [a["order"].index("start")]})
        self.assertIn("unused", a["order"])
        self.assertNotEqual(a["files"], b["files"])
        self.assertEqual(b["functions"]["start"]["span"][0], right.index(b"pub"))
        for roots in ([], ["missing"], ["start", "start"]):
            with self.assertRaises(ValueError):
                a4.extract({"lib.rs": left}, roots)

    def test_no_partial_graph_after_unsupported_or_invalid_input(self):
        start = fn("start", "a")
        for bad in (fn("unused", "missing(a,b)"), fn("start", "b"), fn("later", "a(a,b)"),
                    fn("bad", "let local:u8=a; start(local,b)"), fn("bad", "start(a+1u8,b)"),
                    fn("bad", "crate: :start(a,b)"), fn("bad", "start(a,other)"), b"/* unclosed",
                    b"#[cfg(test)] " + fn("hidden", "a"), b"use foo::bar;", b"unsafe fn x(){}",
                    b"fn f(a:u16,b:u16)->u16{a}", fn("cycle", "cycle(b,a)"),
                    fn("one", "two(a,b)") + fn("two", "one(b,a)")):
            with self.subTest(bad=bad), self.assertRaises(r0.SourceError) as caught:
                plan(start + bad)
            self.assertEqual(caught.exception.entry, "lib.rs")
            self.assertGreaterEqual(caught.exception.offset, len(start))

    def test_discovery_does_not_relax_the_single_entry_contract(self):
        unit = fn("start", "a")
        self.assertEqual(r0.Parser(unit).unit("start")["entry"], "start")
        for expected in (None, "", "other"):
            with self.assertRaisesRegex(r0.SourceError, "wrong entry point"):
                r0.Parser(unit).unit(expected)
        with self.assertRaisesRegex(r0.SourceError, "trailing item"):
            r0.Parser(unit + fn("other", "a")).unit("start")

    def test_parenthesized_arithmetic_remains_a_leaf(self):
        unit = fn("start", "if (a) > b { a } else { b }")
        result = plan(unit)["functions"]["start"]
        self.assertEqual(result["result"], r0.Parser(unit).unit("start")["result"])
        self.assertEqual(result["calls"], [])

    def test_cycles_and_exponential_work(self):
        with self.assertRaisesRegex(r0.SourceError, "recursive"):
            plan(fn("start", "next(a,b)") + fn("next", "start(b,a)"))
        data = fn("f0", "a")
        for i in range(1, 13):
            data += fn(f"f{i}", f"f{i-1}(f{i-1}(a,b),b)")
        with self.assertRaisesRegex(r0.SourceError, "INCONCLUSIVE"):
            plan(data, "f12")

    def test_cli_reads_data_only_and_rejects_redirects(self):
        command = [sys.executable, "-I", "-B", native.ROOT / "tools/extract.py"]
        actual = subprocess.run([*command, self.folder, "--entry", "twice"], capture_output=True, check=True)
        self.assertEqual(actual.stdout, evidence.canonical(a4.extract(self.files, ["twice"])))
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            (folder / "lib.rs").symlink_to(self.folder / "lib.rs")
            bad = subprocess.run([*command, folder, "--entry", "twice"], capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertFalse(bad.stdout)
