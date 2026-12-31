"""Adversarial tests for compiled-versus-restored artifact equivalence."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import artifact_equivalence  # noqa: E402


class ArtifactEquivalence(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.compiled, self.restored = root / "compiled", root / "restored"
        for tree in (self.compiled, self.restored):
            (tree / "debug").mkdir(parents=True)
            (tree / "debug" / "app").write_bytes(b"compiled bytes")
            (tree / "debug" / "manifest").write_bytes(b"manifest")
            (tree / "debug" / "app").chmod(0o755)
            (tree / "debug" / "manifest").chmod(0o644)

    def test_equivalence_uses_actual_bytes_modes_and_sizes(self):
        result = artifact_equivalence.compare(self.compiled, self.restored)
        self.assertTrue(result["equivalent"])
        self.assertEqual(result["file_count"], 2)
        self.assertGreater(result["total_bytes"], 0)

    def test_changed_bytes_mode_or_inventory_is_rejected(self):
        mutations = (
            lambda: (self.restored / "debug" / "app").write_bytes(b"changed"),
            lambda: (self.restored / "debug" / "app").write_bytes(b"compiled ByteS"),
            lambda: (self.restored / "debug" / "app").chmod(0o644),
            lambda: (self.restored / "debug" / "extra").write_bytes(b"extra"),
        )
        for mutate in mutations:
            mutate()
            extra = self.restored / "debug" / "extra"
            if extra.exists():
                extra.chmod(0o644)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                artifact_equivalence.compare(self.compiled, self.restored)
            (self.restored / "debug" / "app").write_bytes(b"compiled bytes")
            (self.restored / "debug" / "app").chmod(0o755)
            if extra.exists():
                extra.unlink()

    def test_symlinks_same_root_and_large_files_are_rejected(self):
        (self.restored / "debug" / "link").symlink_to(self.restored / "debug" / "app")
        with self.assertRaises(ValueError):
            artifact_equivalence.compare(self.compiled, self.restored)
        (self.restored / "debug" / "link").unlink()
        with self.assertRaises(ValueError):
            artifact_equivalence.compare(self.compiled, self.compiled)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", artifact_equivalence.__file__, *args],
                              capture_output=True, text=True, timeout=10)

    def rejected(self, left, right):
        with self.assertRaises((ValueError, OSError)):
            artifact_equivalence.compare(left, right)
        result = self.cli(left, right)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("artifact equivalence failed", result.stderr)

    def test_public_paths_reject_root_and_ancestor_symlinks(self):
        alias = self.compiled.parent / "alias"
        alias.symlink_to(self.compiled, target_is_directory=True)
        with self.assertRaises(ValueError):
            artifact_equivalence.inventory(alias)
        self.rejected(alias, self.restored)
        self.rejected(self.restored, alias)
        self.rejected(alias / "debug", self.restored / "debug")
        self.rejected(self.compiled / "debug" / "..", self.restored)
        self.rejected(self.compiled / "debug", self.compiled)

    def test_missing_empty_and_non_directory_inputs(self):
        empty = self.compiled.parent / "empty"
        self.rejected(empty, self.restored)
        empty.mkdir()
        other = empty.with_name("other")
        other.mkdir()
        self.rejected(empty, other)
        self.rejected(self.compiled / "debug" / "app", self.restored / "debug" / "app")
        (self.restored / "empty").mkdir()
        self.rejected(self.compiled, self.restored)
        (self.restored / "empty").rmdir()
        for root in (self.compiled, self.restored):
            (root / "debug" / "manifest").write_bytes(b"")
        self.rejected(self.compiled, self.restored)

    def test_missing_file_unsupported_modes_and_oversized_sparse_file(self):
        (self.restored / "debug" / "manifest").unlink()
        self.rejected(self.compiled, self.restored)
        for root in (self.compiled, self.restored):
            file = root / "debug" / "manifest"
            file.write_bytes(b"data")
            file.chmod(0o600)
        self.rejected(self.compiled, self.restored)
        for root in (self.compiled, self.restored):
            file = root / "debug" / "manifest"
            file.chmod(0o644)
            with file.open("wb") as stream:
                stream.truncate(artifact_equivalence.MAX_FILE_BYTES + 1)
        self.rejected(self.compiled, self.restored)

    def test_disallow_linked_copies(self):
        app = self.restored / "debug" / "app"
        app.unlink()
        os.link(self.compiled / "debug" / "app", app)
        self.rejected(self.compiled, self.restored)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires a POSIX FIFO")
    def test_special_file_is_never_skipped_or_read(self):
        os.mkfifo(self.restored / "ignored")
        self.rejected(self.compiled, self.restored)

    def test_limits_count_directories_and_files_before_reading(self):
        limits = dict(MAX_ENTRIES=3, MAX_FILES=2, MAX_DEPTH=2, MAX_FILE_BYTES=14, MAX_TREE_BYTES=22)
        with patch.multiple(artifact_equivalence, **limits):
            self.assertEqual(artifact_equivalence.compare(self.compiled, self.restored)["total_bytes"], 22)
            for name, value in limits.items():
                with self.subTest(limit=name), patch.object(artifact_equivalence, name, value - 1), \
                        self.assertRaises(ValueError):
                    artifact_equivalence.compare(self.compiled, self.restored)

    def test_scan_error_and_changes_are_not_silently_discarded(self):
        original = os.scandir

        def denied(path):
            if path.name == "debug":
                raise PermissionError("test")
            return original(path)

        with patch.object(os, "scandir", side_effect=denied), self.assertRaises(PermissionError):
            artifact_equivalence.compare(self.compiled, self.restored)

        digest = artifact_equivalence._digest

        def edited(path, info):
            result = digest(path, info)
            path.write_bytes(b"edited")
            return result

        with patch.object(artifact_equivalence, "_digest", side_effect=edited), \
                self.assertRaisesRegex(ValueError, "changed"):
            artifact_equivalence.compare(self.compiled, self.restored)

    def test_cli_reports_canonical_summary(self):
        result = artifact_equivalence.main([str(self.compiled), str(self.restored)])
        self.assertEqual(result["format"], artifact_equivalence.FORMAT)
        cli = self.cli(self.compiled, self.restored)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertEqual(cli.stdout, "artifact-equivalence " + json.dumps(result, sort_keys=True) + "\n")
        self.assertEqual(result, artifact_equivalence.compare(self.restored, self.compiled))


if __name__ == "__main__":
    unittest.main()
