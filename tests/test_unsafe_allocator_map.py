"""Adversarial B8/D5 controls for the real unsafe allocator meter."""

from pathlib import Path
import json
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import unsafe_allocator_map as mapping  # noqa: E402


class UnsafeAllocatorMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.path = cls.root / mapping.PROFILE
        if cls.path.is_file():
            cls.source = cls.path.read_bytes()
        else:
            cls.source = (b'use std::alloc::{GlobalAlloc, Layout, System}; use std::sync::atomic::{AtomicUsize, Ordering};\n'
                          b'static ALLOC: AtomicUsize = AtomicUsize::new(0); static ZEROED: AtomicUsize = AtomicUsize::new(0);\n'
                          b'static REALLOC: AtomicUsize = AtomicUsize::new(0); static FREE: AtomicUsize = AtomicUsize::new(0);\n'
                          b'static REQUESTED: AtomicUsize = AtomicUsize::new(0); static RELEASED: AtomicUsize = AtomicUsize::new(0);\n'
                          b'unsafe impl GlobalAlloc for Meter { unsafe fn alloc(&self, layout: Layout) -> *mut u8 { ALLOC.fetch_add(1, Ordering::SeqCst); REQUESTED.fetch_add(layout.size(), Ordering::SeqCst); unsafe { System.alloc(layout) } }\n'
                          b'unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 { ZEROED.fetch_add(1, Ordering::SeqCst); REQUESTED.fetch_add(layout.size(), Ordering::SeqCst); unsafe { System.alloc_zeroed(layout) } }\n'
                          b'unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, size: usize) -> *mut u8 { REALLOC.fetch_add(1, Ordering::SeqCst); REQUESTED.fetch_add(size, Ordering::SeqCst); let result = unsafe { System.realloc(ptr, layout, size) }; if !result.is_null() { RELEASED.fetch_add(layout.size(), Ordering::SeqCst); } result }\n'
                          b'unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) { FREE.fetch_add(1, Ordering::SeqCst); RELEASED.fetch_add(layout.size(), Ordering::SeqCst); unsafe { System.dealloc(ptr, layout) } } }\n'
                          b'fn snapshot() { let before = snapshot(); let after = snapshot(); let _ = u8::try_from(after[i] - before[i]).unwrap(); }')

    def test_real_meter_binds_all_unsafe_forwarding_obligations(self):
        report = mapping.map_source(mapping.PROFILE, self.source)
        self.assertEqual(report["format"], mapping.FORMAT)
        self.assertEqual(tuple(report["methods"]), ("alloc", "zeroed", "realloc", "free"))
        self.assertEqual(report["counters"], mapping.FIELDS)
        self.assertEqual(len(report["obligations"]), 5)

    def test_forwarding_and_order_mutations_are_rejected(self):
        for changed in mapping.controls(self.source):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    mapping.map_source(mapping.PROFILE, changed)

    def test_window_validator_binds_six_counter_semantics(self):
        events = [1, 0, 0, 0, 13, 0]
        expected = {"alloc": 1, "zeroed": 0, "realloc": 0, "free": 0, "requested": 13, "released": 0}
        self.assertTrue(mapping.validate_window(events, expected))
        for bad in ([1, 0, 0, 0, 12, 0], [1, 0, 0, 0, 13, 1], [1, 0], [True, 0, 0, 0, 13, 0]):
            with self.assertRaises(ValueError):
                mapping.validate_window(bad, expected)
        with self.assertRaises(ValueError):
            mapping.validate_window(events, {"alloc": 1, "requested": 13})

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
