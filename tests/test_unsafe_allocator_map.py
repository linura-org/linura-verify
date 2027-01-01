"""Adversarial B8/D5 controls for the real unsafe allocator meter."""

from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffer_allocation  # noqa: E402
from tools import unsafe_allocator_map as mapping  # noqa: E402


class UnsafeAllocatorMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.path = cls.root / mapping.PROFILE
        cls.source = cls.path.read_bytes()

    def test_real_meter_binds_all_unsafe_forwarding_obligations(self):
        report = mapping.map_source(mapping.PROFILE, self.source)
        self.assertEqual(report["format"], mapping.FORMAT)
        self.assertEqual(tuple(report["methods"]), ("alloc", "zeroed", "realloc", "free"))
        self.assertEqual(report["counters"], mapping.FIELDS)
        self.assertEqual(len(report["obligations"]), 5)

    def test_forwarding_and_order_mutations_are_rejected(self):
        mutants = mapping.controls(self.source)
        self.assertEqual(len(set(mutants)), 13)
        for changed in mutants:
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
        report = mapping.report(root)
        result = subprocess.run([sys.executable, "-I", "-B", mapping.__file__, str(root)],
                                check=True, capture_output=True, text=True, timeout=15)
        self.assertEqual(json.loads(result.stdout), json.loads(json.dumps(report)))
        self.assertTrue(report["diagnostic_only"])

    def test_closed_input_and_caller(self):
        for changed in (b"", self.source + b"\n", b"a" * (mapping.MAX_SOURCE + 1), self.source.decode()):
            with self.assertRaises(ValueError):
                mapping.map_source(mapping.PROFILE, changed)
        with self.assertRaises(ValueError):
            mapping.map_source("meter.rs", self.source)
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / mapping.PROFILE
            path.parent.mkdir(parents=True)
            path.write_bytes(self.source)
            trial = path.with_name("trial.rs")
            for source in (None, b"fn main() {}"):
                if source is not None:
                    trial.write_bytes(source)
                with self.assertRaises(ValueError):
                    mapping.repository_map(root)
            trial.write_bytes(self.path.with_name("trial.rs").read_bytes())
            self.assertEqual(mapping.repository_map(root), mapping.repository_map(self.root))
            path.unlink()
            path.symlink_to(self.path)
            with self.assertRaises(ValueError):
                mapping.repository_map(root)

    def test_window_positions_and_cleanup(self):
        table = {name: dict(zip(mapping.FIELDS, values, strict=True))
                 for name, (_, values) in mapping.catalogue().items() if values is not None}
        _, baseline, control = buffer_allocation.corpus()
        for raw, mode in ((baseline, False), (control, True)):
            mapping.verify_windows(raw, mode, table)
            for index in (2, -7, -1):
                damaged = bytearray(raw)
                damaged[index] ^= 1
                with self.assertRaises(ValueError):
                    mapping.verify_windows(bytes(damaged), mode, table)
            for bad in (raw[:-1], raw + b"0"):
                with self.assertRaises(ValueError):
                    mapping.verify_windows(bad, mode, table)
            with self.assertRaises(ValueError):
                mapping.verify_windows(raw, not mode, table)

    def test_meter_requires_independent_scope_and_resize_controls(self):
        files, *_, scope = buffer_allocation.prepare()
        _, data, expected, measured = mapping.prepare(files, scope["subject"])
        labels = list(mapping.catalogue())
        packets = dict(zip(labels, json.loads(data), strict=True))
        values = dict(zip(labels, json.loads(expected), strict=True))
        for name, success, released in (("failed", False, 0), ("success", True, 19)):
            self.assertEqual(packets[name][1], [{"resize": dict(old=19, size=32, success=success)}])
            self.assertEqual(values[name], [0, 0, 1, 0, 32, released])
        self.assertIsNone(values["wrap"])
        self.assertIsNone(values["too-wide"])
        self.assertEqual(values["maximum"][-1], 255)
        observed = {name: scope for name in buffer_allocation.PHASES}
        with self.assertRaises(ValueError):
            buffer_allocation.validate_meter(observed)
        observed[mapping.PHASE] = measured
        buffer_allocation.validate_meter(observed)
        for key in measured:
            with self.assertRaises(ValueError):
                buffer_allocation.validate_meter(observed | {mapping.PHASE: measured | {key: False}})
        fake = {name: row | {"subject": "0" * 64} for name, row in observed.items()}
        with self.assertRaises(ValueError):
            buffer_allocation.validate_meter(fake)
