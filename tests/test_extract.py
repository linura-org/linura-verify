"""The source inspector must keep diagnostics separate from the complete graph."""

import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a4, a5, evidence, extract, native, r0  # noqa: E402


class Diagnostics(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.lib = self.root / "lib.rs"
        self.lib.write_bytes(b"pub fn run(a:u8,b:u8)->u8 { a }")

    def inspect(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", native.ROOT / "tools/extract.py",
                               self.root, "--entry", "run", *args], capture_output=True, timeout=10)

    def rejected(self, reason, *, profile="a4", stage="extract"):
        result = self.inspect("--profile", profile, "--diagnostics", "json")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        row = json.loads(result.stderr)
        self.assertEqual(result.stderr, evidence.canonical(row))
        self.assertEqual(row.pop("format"), "linura-verify.extraction-error/v1")
        self.assertEqual(row.pop("reason"), reason)
        self.assertEqual(row.pop("profile"), profile.upper() + "/v1")
        self.assertEqual(row.pop("stage"), stage)
        return row

    def test_graph_bytes_and_default_diagnostics_are_unchanged(self):
        for name, profile in (("a4", a4), ("a5", a5)):
            result = self.inspect("--profile", name, "--diagnostics", "json")
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            self.assertEqual(result.stdout, evidence.canonical(profile.extract(a4.read_crate(self.root), ["run"])))
        self.lib.write_bytes(b"/*")
        result = self.inspect()
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertEqual(result.stderr.decode().splitlines(),
                         ["Extraction failed: INVALID at byte 0: lib.rs: unterminated comment"])

    def test_disconnected_module_uses_original_byte_offset_for_both_profiles(self):
        self.lib.write_bytes(b"mod extra;" + self.lib.read_bytes())
        source = "// π\r\nfn other(a:u8,b:u8)->u8 { hidden(a,b) }".encode()
        (self.root / "extra.rs").write_bytes(source)
        for profile in ("a4", "a5"):
            row = self.rejected("UNSUPPORTED", profile=profile)
            self.assertEqual(row, dict(file="extra.rs", offset=source.index(b"hidden"),
                                       detail="unresolved direct call"))

    def test_syntax_limits_and_argument_names(self):
        for data, reason, detail, start in (
            (b"fn run() { @ }", "UNSUPPORTED", "outside R0 token set", 11),
            (b"// \xff", "INVALID", "invalid UTF-8", 3),
            (b"fn " + b"a" * 65, "INCONCLUSIVE", "identifier limit", 3),
            (b"fn run() { private(1u8) } fn private() {}", "INVALID", "wrong arguments for direct call", 11),
        ):
            with self.subTest(detail=detail):
                self.lib.write_bytes(data)
                self.assertEqual(self.rejected(reason, profile="a5"), dict(file="lib.rs", offset=start, detail=detail))

    def test_inventory_failures_omit_paths_and_have_no_invented_source_location(self):
        self.lib.write_bytes(b"fn other(a:u8,b:u8)->u8 { a }")
        self.assertEqual(self.rejected("INVALID"), dict(detail="invalid crate inventory or entry selection"))
        self.lib.write_bytes(b" " * (r0.MAX_SOURCE + 1))
        self.assertEqual(self.rejected("INCONCLUSIVE", stage="read"),
                         dict(detail="could not obtain a stable source inventory"))

    def test_changed_files_cannot_publish_the_original_graph(self):
        files = a4.read_crate(self.root)
        with patch.object(a4, "read_crate", side_effect=[files, {}]), patch.object(sys, "stderr") as err, \
                patch.object(sys, "stdout") as out, self.assertRaises(SystemExit) as caught:
            err.buffer = io.BytesIO()
            extract.main([str(self.root), "--entry", "run", "--diagnostics", "json"])
        self.assertEqual(caught.exception.code, 1)
        out.buffer.write.assert_not_called()
        report = json.loads(err.buffer.getvalue())
        self.assertEqual((report["reason"], report["stage"]), ("INCONCLUSIVE", "recheck"))
