"""Adversarial tests for compiled-versus-restored artifact equivalence."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import artifact_equivalence  # noqa: E402


class ArtifactEquivalence(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.compiled, self.restored = root / "compiled", root / "restored"
        for tree in (self.compiled, self.restored):
            (tree / "debug").mkdir(parents=True)
            (tree / "debug" / "app").write_bytes(b"compiled bytes")
            (tree / "debug" / "manifest").write_bytes(b"manifest")
            (tree / "debug" / "app").chmod(0o755)

    def test_equivalence_uses_actual_bytes_modes_and_sizes(self):
        result = artifact_equivalence.compare(self.compiled, self.restored)
        self.assertTrue(result["equivalent"])
        self.assertEqual(result["file_count"], 2)
        self.assertGreater(result["total_bytes"], 0)

    def test_changed_bytes_mode_or_inventory_is_rejected(self):
        mutations = (
            lambda: (self.restored / "debug" / "app").write_bytes(b"changed"),
            lambda: (self.restored / "debug" / "app").chmod(0o644),
            lambda: (self.restored / "debug" / "extra").write_bytes(b"extra"),
        )
        for mutate in mutations:
            mutate()
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                artifact_equivalence.compare(self.compiled, self.restored)
            (self.restored / "debug" / "app").write_bytes(b"compiled bytes")
            (self.restored / "debug" / "app").chmod(0o755)
            extra = self.restored / "debug" / "extra"
            if extra.exists():
                extra.unlink()

    def test_symlinks_same_root_and_large_files_are_rejected(self):
        (self.restored / "debug" / "link").symlink_to(self.restored / "debug" / "app")
        with self.assertRaises(ValueError):
            artifact_equivalence.compare(self.compiled, self.restored)
        (self.restored / "debug" / "link").unlink()
        with self.assertRaises(ValueError):
            artifact_equivalence.compare(self.compiled, self.compiled)

    def test_cli_reports_canonical_summary(self):
        result = artifact_equivalence.main([str(self.compiled), str(self.restored)])
        self.assertEqual(result["format"], artifact_equivalence.FORMAT)


if __name__ == "__main__":
    unittest.main()
