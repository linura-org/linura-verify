"""Adversarial body inventory and disconnected-call controls."""

import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import body_inventory as inventory  # noqa: E402


class BodyInventoryTests(unittest.TestCase):
    SOURCE = b"""fn main() { helper(); }
fn helper() { if true { return; } panic!(\"fault\"); }
fn disconnected() -> Option<()> { loop { break; } None? }
"""

    def test_inventory_preserves_bodies_edges_and_disconnected_code(self):
        report = inventory.inventory({"fixture.rs": self.SOURCE}, ("main",))
        self.assertEqual([body["name"] for body in report["bodies"]], ["main", "helper", "disconnected"])
        self.assertEqual(report["edges"]["main"], ("helper",))
        self.assertEqual(report["disconnected"], ("disconnected",))
        self.assertEqual(report["unresolved"], ())
        self.assertIn("if", report["bodies"][1]["controls"])
        self.assertIn("panic!", report["bodies"][1]["exits"])

    def test_missing_roots_and_unresolved_calls_fail_closed(self):
        with self.assertRaises(ValueError):
            inventory.inventory({"fixture.rs": b"fn main() { missing(); }"}, ("other",))
        report = inventory.inventory({"fixture.rs": b"fn main() { missing(); }"}, ("main",))
        self.assertEqual(report["unresolved"], ("missing",))

    def test_duplicate_and_unclosed_bodies_fail_closed(self):
        for text in (b"fn main() {} fn main() {}", b"fn main() { if true {"):
            with self.assertRaises(ValueError):
                inventory.inventory({"fixture.rs": text}, ("main",))

    def test_negative_controls_are_distinct_and_bounded(self):
        source = self.SOURCE
        controls = inventory.controls(source)
        self.assertEqual(len(controls), 3)
        self.assertEqual(len(set(controls)), 3)
        for changed in controls:
            self.assertLessEqual(len(changed), len(self.SOURCE))
            self.assertNotEqual(changed, source)
        original = inventory.scan("fixture.rs", source)
        self.assertIn("return", original[1].exits)
        self.assertIn("?", original[2].exits)
        self.assertEqual(inventory.scan("fixture.rs", controls[0])[1].exits, ("panic!",))
        self.assertEqual(inventory.scan("fixture.rs", controls[1])[2].exits, ("break",))
        with self.assertRaises(ValueError):
            inventory.scan("fixture.rs", controls[2])
        for absent in (source.replace(b"?", b""), source.replace(b"return;", b""), b'fn main(){ /* return ? */ }'):
            with self.assertRaises(ValueError):
                inventory.controls(absent)

    def test_repository_entry_requires_a_real_profile(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / inventory.PROFILE).read_bytes()
        report = inventory.repository_inventory(root)
        self.assertIn("main", {body["name"] for body in report["bodies"]})
        self.assertEqual(report["edges"], {
            "apply": (), "fifo_push": (), "fifo_step": ("fifo_push",), "helper": (),
            "call": ("apply", "fifo_push", "fifo_step", "helper"),
            "diagnose": ("call",), "main": ("diagnose",)})
        self.assertEqual(report["disconnected"], ())
        self.assertEqual([b["name"] for b in report["bodies"]],
                         ["apply", "fifo_push", "fifo_step", "helper", "call", "diagnose", "main"])
        self.assertEqual([b["exits"] for b in report["bodies"]], [
            ("?", "panic!"), ("return",), ("return", "?", "panic!"), ("return", "?"),
            ("?", "panic!"), ("return",), ("unwrap(",)])
        for body in report["bodies"]:
            actual = source[body["start"]:body["end"]]
            self.assertTrue(actual.startswith(b"fn " + body["name"].encode() + b"("))
            self.assertTrue(actual.endswith(b"}"))
            self.assertNotIn("let", body["calls"])
        self.assertIn("apply", report["unresolved"])
        self.assertTrue(any(s["caller"] == "helper" and s["name"] == "apply"
                            for s in report["unresolved_sites"]))
        for change in (dict(disconnected=("main",)), dict(edges={}), dict(unresolved=())):
            with self.assertRaises(ValueError):
                inventory.validate(report | change)
        for site in report["unresolved_sites"]:
            self.assertEqual(site["path"], inventory.PROFILE)
            self.assertTrue(source[site["offset"]:].startswith(site["name"].encode() + b"("))
        with TemporaryDirectory() as work:
            for args in ([], [str(root)]):
                result = subprocess.run([sys.executable, "-I", "-B", str(root / "tools/body_inventory.py"), *args],
                                        check=True, stdout=subprocess.PIPE, cwd=work, timeout=15)
                self.assertEqual(json.loads(result.stdout), json.loads(json.dumps(report)))

    def test_real_mutations_change_the_report_even_with_repeated_markers(self):
        path = inventory.PROFILE
        source = (Path(__file__).resolve().parents[1] / path).read_bytes()
        original = inventory.inventory({path: source}, ("main",))
        controls = inventory.controls(source)
        for marker, changed in zip(("return", "?"), controls[:2], strict=True):
            report = inventory.inventory({path: changed}, ("main",))
            delta = [(before["name"], set(before["exits"]) - set(after["exits"]))
                     for before, after in zip(original["bodies"], report["bodies"], strict=True)
                     if before["exits"] != after["exits"]]
            self.assertEqual(len(delta), 1)
            self.assertEqual(delta[0][1], {marker})
            self.assertEqual(report["edges"], original["edges"])
        with self.assertRaises(ValueError):
            inventory.inventory({path: controls[2]}, ("main",))
        with self.assertRaises(ValueError):
            inventory.controls(b"fn f(){ a()?; b()?; return; }")

    def test_duplicates_and_edges_across_files(self):
        files = {"first.rs": self.SOURCE, "second.rs": b"fn main() {}"}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            inventory.inventory(files, ("main",))
        files = {"z.rs": b"fn leaf(){main();}", "a.rs": b"fn main(){leaf();} fn extra(){unknown();}"}
        report = inventory.inventory(files, ("main",))
        self.assertEqual(report, inventory.inventory(dict(reversed(list(files.items()))), ("main",)))
        self.assertEqual(report["edges"], {"main": ("leaf",), "leaf": ("main",), "extra": ()})
        self.assertEqual(report["disconnected"], ("extra",))
        self.assertEqual(report["unresolved"], ("unknown",))
        self.assertEqual(report["unresolved_sites"][0]["offset"], files["a.rs"].index(b"unknown"))
        for roots in ((), ("main", "main"), ("leaf", "missing"), ([],)):
            with self.assertRaises(ValueError):
                inventory.inventory(files, roots)

    def test_comments_strings_boundaries_and_whitespace(self):
        fake = b"fn main() { call(); if true { return; } }"
        for comment in (b"// " + fake + b"\n", b"/* /* } */ " + fake + b" */"):
            with self.assertRaises(ValueError):
                inventory.inventory({"x.rs": comment + b"fn other(){}"}, ("main",))
        source = (b'// fn fake() {}\r\nfn main(){ let s = "fn fake() { \\" // bad()? }"; '
                  b'/* } /* ghost() */ { */ return_value(); breakfast(); panic ! ("?"); x.unwrap (); }')
        body, = inventory.scan("x.rs", source)
        self.assertEqual((body.start, body.end), (source.index(b"fn main"), len(source)))
        self.assertEqual(body.calls, ("breakfast", "return_value", "unwrap"))
        self.assertEqual(body.controls, ())
        self.assertEqual(body.exits, ("panic!", "unwrap("))

    def test_qualified_and_bound_calls_do_not_reach_free_functions(self):
        for call in (b"obj.helper()", b"other::helper()", b"let helper = f; helper()"):
            source = b"fn main(){" + call + b";} fn helper(){}"
            report = inventory.inventory({"x.rs": source}, ("main",))
            self.assertEqual(report["disconnected"], ("helper",))
            self.assertEqual(report["unresolved"], ("helper",))

    def test_malformed_and_unsupported_sources_are_rejected(self):
        for source in (b"fn main(){}}", b"} fn main(){}", b"fn main(){} {", b"fn main(){[(])}",
                       b"fn main(); fn next(){}", b"fn main() fn other(){}", b"fn main( { }",
                       b"fn main(){fn local(){}}", b"fn main(){} /*", b'fn main(){"unclosed}',
                       b'fn main(){r"fake";}', b"fn main(){let c = '}';}", b"fn main(){unseen!();}",
                       b"#[cfg(test)] fn main(){}", b"fn main<T>(){}", b"fn main(){f::<u8>();}",
                       b"impl<T> T { fn main(){} }", b"trait T { fn main(); }", b"fn main(){\xff}", b"fn main(){} trailing"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                inventory.scan("x.rs", source)

    def test_bounded_files_identifiers_items_depth_and_input_bytes(self):
        single = b"fn main(){}"
        maximum = single.ljust(inventory.r0.MAX_SOURCE)
        self.assertEqual(inventory.scan("file.rs", maximum)[0].end, len(single))
        for files in ({"x.rs": maximum + b" "}, {"x.rs": b"fn " + b"a"*65 + b"(){}"},
                      {"x.rs": b"fn main()" + b"{"*129 + b"}"*129},
                      {"x.rs": single + b"".join(f"fn n{i}(){{}}".encode() for i in range(128))},
                      {"x.rs": b"fn main(){} /*" + b"/*"*128 + b"*/"*129}):
            with self.assertRaises(ValueError):
                inventory.inventory(files, ("main",))
        for count, width in ((5, len(maximum)), (33, 64)):
            files = {f"{i}.rs": f"fn n{i}(){{}}".encode().ljust(width) for i in range(count)}
            with self.assertRaises(ValueError):
                inventory.inventory(files, ("n0",))
        with TemporaryDirectory() as tmp:
            profile = Path(tmp) / inventory.PROFILE
            profile.parent.mkdir(parents=True)
            profile.write_bytes(maximum + b" ")
            with self.assertRaises(ValueError):
                inventory.repository_inventory(tmp)


    def test_source_manifest_binds_real_bytes_and_rejects_stale_digest(self):
        source = self.SOURCE
        report = inventory.bind(inventory.inventory({"fixture.rs": source}, ("main",)),
                                {"fixture.rs": source})
        self.assertEqual(report["source_manifest"]["files"][0]["path"], "fixture.rs")
        self.assertEqual(report["source_manifest"]["bytes"], len(source))
        changed = source.replace(b"helper();", b"disconnected();")
        changed_report = inventory.bind(inventory.inventory({"fixture.rs": changed}, ("main",)),
                                        {"fixture.rs": changed})
        self.assertNotEqual(report["source_manifest_sha256"], changed_report["source_manifest_sha256"])
        with self.assertRaisesRegex(ValueError, "source"):
            inventory.bind(report, {"fixture.rs": changed})
        with self.assertRaisesRegex(ValueError, "digest"):
            inventory.validate(report | {"source_manifest_sha256": "0" * 64})

    def test_repository_cli_emits_the_bound_lifetime_source(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, "-I", "-B", str(root / "tools/body_inventory.py")],
                                check=True, stdout=subprocess.PIPE, cwd=root, timeout=15)
        report = json.loads(result.stdout)
        self.assertEqual(report["source_manifest"]["format"],
                         "linura-verify.rust-source-manifest/v1")
        self.assertEqual(report["source_manifest"]["files"][0]["path"], inventory.PROFILE)
        self.assertEqual(len(report["source_manifest_sha256"]), 64)

if __name__ == "__main__":
    unittest.main()
