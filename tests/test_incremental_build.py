"""Diagnostic object cache controls. No compiler, remote cache or runner needed."""

from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import incremental_build as cache, native, replay  # noqa: E402


@unittest.skipUnless(sys.platform == "linux", "only the pinned Linux build uses diagnostic objects")
class IncrementalBuild(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = Path(tmp.name).resolve()
        self.folder = self.runner / "objects"
        self.folder.mkdir(mode=0o700)
        self.path = self.folder / "diagnostic-v1.bin"
        self.compiler = self.runner / "toolchain/bin/lean"
        self.compiler.parent.mkdir(parents=True)
        self.compiler.write_bytes(b"test compiler")
        self.sources = {name: name.encode() for name in cache._OBJECTS}
        self.flags = ("-DwarningAsError=true",)
        self.objects = {name: b"olean:" + data for name, data in self.sources.items()}
        self.bundle = b"".join(self.objects.values())
        self.args = (self.compiler, self.sources, self.flags)
        pins = {name: (len(data), sha256(data).hexdigest()) for name, data in self.objects.items()}
        for context in (
            patch.dict(os.environ, RUNNER_TEMP=str(self.runner), LINURA_VERIFY_OBJECTS=str(self.folder)),
            patch.object(cache.platform, "machine", return_value="x86_64"),
            patch.object(native, "lean_pin", return_value=cache._ARCHIVE),
            patch.multiple(cache, _SOURCES=replay.identity(self.sources), _OBJECTS=pins,
                           _COMPILER=sha256(self.compiler.read_bytes()).hexdigest()),
        ):
            context.start()
            self.addCleanup(context.stop)

    def test_exact_immutable_snapshot_and_no_replacement(self):
        self.assertIsNone(cache.load(*self.args))
        self.assertTrue(cache.save(*self.args, self.objects))
        self.assertEqual(self.path.read_bytes(), self.bundle)
        self.assertFalse(cache.save(*self.args, self.objects))
        loaded = cache.load(*self.args)
        self.path.write_bytes(b"replaced after verification")
        self.assertEqual(loaded, self.objects)
        self.assertIsNone(cache.load(*self.args))
        self.assertFalse(cache.save(*self.args, self.objects))
        self.assertEqual(self.path.read_bytes(), b"replaced after verification")

    def test_changed_toolchain_host_or_source_closure(self):
        self.path.write_bytes(self.bundle)
        for flags in ((), (*self.flags, "--run"), ("-DwarningAsError=false",)):
            self.assertIsNone(cache.load(self.compiler, self.sources, flags))
        for change in (dict(self.sources, Extra=b"extra"),
                       dict(self.sources, LengthField=b"import Other"),
                       dict(self.sources, FixedBuffer=bytearray(self.sources["FixedBuffer"])),
                       {"FifoHistory": self.sources["FifoHistory"]}):
            self.assertIsNone(cache.load(self.compiler, change, self.flags))
        with patch.object(cache.platform, "machine", return_value="aarch64"):
            self.assertIsNone(cache.load(*self.args))
        version, _, archive = cache._ARCHIVE
        with patch.object(native, "lean_pin", return_value=(version, "0" * 64, archive)):
            self.assertIsNone(cache.load(*self.args))
        self.compiler.write_bytes(b"next compiler")
        self.assertIsNone(cache.load(*self.args))
        self.path.unlink()
        self.assertFalse(cache.save(*self.args, self.objects))
        self.assertFalse(self.path.exists())

    def test_rejects_missing_extra_reordered_and_tampered_bytes(self):
        for data in (b"", self.bundle[:-1], self.bundle + b"x",
                     b"".join(reversed(self.objects.values())),
                     self.bundle[:-1] + b"!", b"!" + self.bundle[1:]):
            self.path.write_bytes(data)
            self.assertIsNone(cache.load(*self.args))
        self.path.unlink()
        for change in (dict(self.objects, Unknown=b"x"), {},
                       dict(self.objects, SliceBounds=bytearray(self.objects["SliceBounds"])),
                       dict(self.objects, LengthField=b"olean:LengthFielD")):
            self.assertFalse(cache.save(*self.args, change))
            self.assertEqual(list(self.folder.iterdir()), [])

    def test_only_a_preexisting_private_runner_child(self):
        missing = self.runner / "missing"
        alias = self.runner / "alias"
        alias.symlink_to(self.folder, target_is_directory=True)
        for key, value in (("LINURA_VERIFY_OBJECTS", ""), ("LINURA_VERIFY_OBJECTS", "objects"),
                           ("LINURA_VERIFY_OBJECTS", str(missing)), ("LINURA_VERIFY_OBJECTS", str(alias)),
                           ("RUNNER_TEMP", ""), ("RUNNER_TEMP", str(self.runner.parent))):
            with self.subTest(key=key, value=value), patch.dict(os.environ, {key: value}):
                self.assertFalse(cache.save(*self.args, self.objects))
                self.assertIsNone(cache.load(*self.args))
        self.assertFalse(missing.exists())
        self.folder.chmod(0o755)
        self.assertFalse(cache.save(*self.args, self.objects))
        self.path.write_bytes(self.bundle)
        self.assertIsNone(cache.load(*self.args))

    def test_excludes_checkout_and_compiler_directories(self):
        for directory in (self.runner / "checkout", self.compiler.parent.parent / "lib"):
            folder = directory / "objects"
            folder.mkdir(mode=0o700, parents=True)
            with patch.dict(os.environ, RUNNER_TEMP=str(directory), LINURA_VERIFY_OBJECTS=str(folder)), \
                    patch.object(native, "ROOT", self.runner / "checkout"):
                self.assertFalse(cache.save(*self.args, self.objects))
                (folder / "diagnostic-v1.bin").write_bytes(self.bundle)
                self.assertIsNone(cache.load(*self.args))

    def test_rejects_aliases_special_files_and_unexpected_entries(self):
        other = self.runner / "other"
        other.write_bytes(self.bundle)
        self.path.symlink_to(other)
        self.assertIsNone(cache.load(*self.args))
        self.assertFalse(cache.save(*self.args, self.objects))
        self.path.unlink()
        os.link(other, self.path)
        self.assertIsNone(cache.load(*self.args))
        self.path.unlink()
        os.mkfifo(self.path)
        self.assertIsNone(cache.load(*self.args))
        self.path.unlink()
        (self.folder / "Other.olean").touch()
        self.assertFalse(cache.save(*self.args, self.objects))
        self.path.write_bytes(self.bundle)
        self.assertIsNone(cache.load(*self.args))

    def test_publication_race_cannot_overwrite_the_first_file(self):
        def concurrent_write(_, path):
            path.write_bytes(b"existing")
            raise FileExistsError

        with patch.object(os, "link", side_effect=concurrent_write):
            self.assertFalse(cache.save(*self.args, self.objects))
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), b"existing")
        self.assertIsNone(cache.load(*self.args))


if __name__ == "__main__":
    unittest.main()
