"""Controls for the real atomic publication source mapping."""

from pathlib import Path
import json
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import publication_source_map as mapping  # noqa: E402


class PublicationSourceMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.path = cls.root / mapping.PROFILE
        if cls.path.is_file():
            cls.source = cls.path.read_bytes()
        else:
            cls.source = (b'#![forbid(unsafe_code)]\nuse std::sync::atomic::{AtomicUsize, Ordering};\n'
                          b'fn wait(counter: &AtomicUsize, generation: usize) -> usize { let observed = counter.load(Ordering::Acquire); observed }\n'
                          b'fn main() { let payload = AtomicUsize::new(0); let ready = AtomicUsize::new(0); let free = AtomicUsize::new(0);\n'
                          b'scope.spawn(|| { let ack = wait(&free, i); payload.store(((i + 1) << 8) | usize::from(item), Ordering::Relaxed); ready.store(i + 1, Ordering::Release); });\n'
                          b'scope.spawn(|| { let observed = wait(&ready, i + 1); let word = payload.load(Ordering::Relaxed); free.store(i + 1, Ordering::Release); }); }')

    def test_real_profile_binds_all_handshake_orders(self):
        report = mapping.map_source(mapping.PROFILE, self.source)
        self.assertEqual(report["format"], mapping.FORMAT)
        self.assertEqual(report["orders"], {"poll": "Acquire", "publish": "Release",
                                             "read": "Relaxed", "return": "Release"})
        self.assertEqual(tuple(report["spans"]), ("wait", "producer", "consumer"))
        self.assertEqual(len(report["obligations"]), 6)

    def test_order_mutations_are_rejected(self):
        for changed in mapping.controls(self.source):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    mapping.map_source(mapping.PROFILE, changed)

    def test_path_and_unsafe_controls_fail_closed(self):
        with self.assertRaises(ValueError):
            mapping.map_source("other.rs", self.source)
        with self.assertRaises(ValueError):
            mapping.map_source(mapping.PROFILE, self.source.replace(b"forbid(unsafe_code)", b"allow(unsafe_code)"))

    def test_cli_is_diagnostic_and_reads_the_repository(self):
        root = self.root
        if not self.path.is_file():
            from tempfile import TemporaryDirectory
            self.tmp = TemporaryDirectory()
            root = Path(self.tmp.name)
            (root / mapping.PROFILE).parent.mkdir(parents=True)
            (root / mapping.PROFILE).write_bytes(self.source)
        report = mapping.report(root)
        result = subprocess.run([sys.executable, "-I", "-B", mapping.__file__, str(root)],
                                check=True, capture_output=True, text=True, timeout=15)
        self.assertEqual(json.loads(result.stdout), json.loads(json.dumps(report)))
        self.assertTrue(report["diagnostic_only"])

