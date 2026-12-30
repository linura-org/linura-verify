"""Audit framing, witnessed control failures and separation from public replay."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import fixed_buffer as fixture, native  # noqa: E402


class FixedBuffer(unittest.TestCase):
    def test_exact_capacity_and_failed_push_observations(self):
        empty = bytes(10)
        self.assertEqual(fixture.observe(0, b"*"), empty + b"\0*" + empty)
        one = b"\1\0*\1*" + bytes(6)
        self.assertEqual(fixture.observe(1, b"*c"), empty + b"\1\0" + one + b"\0c" + one)
        self.assertEqual(fixture.observe(1, b"*c", overwrite=True),
                         empty + b"\1\0" + one + b"\0c" + one.replace(b"*", b"c"))
        self.assertEqual(fixture.observe(1, b"", expose=True), b"\0\0\1\0\1\0" + bytes(4))
        self.assertNotEqual(fixture.observe(1, b""), fixture.observe(1, b"\0"))

    def test_each_prefix_and_probe_round_trip(self):
        data, good, spare, changed, counts = fixture.corpus()
        self.assertEqual(counts, dict(cases=1030, pushes=4939, rejected=2055,
                                      spare_mismatches=773, overwrite_mismatches=772))
        self.assertEqual(len({good, spare, changed}), 3)
        pos = offset = 0
        capacities, rejected, accepted = set(), set(), set()
        for capacity, raw in fixture.cases():
            capacities.add(capacity)
            self.assertEqual(int.from_bytes(data[pos:pos + 2], "little"), capacity)
            self.assertEqual(int.from_bytes(data[pos + 2:pos + 4], "little"), len(raw))
            self.assertEqual(data[pos + 4:pos + 4 + len(raw)], raw)
            pos += 4 + len(raw)
            prefix = bytearray()
            for step in range(len(raw) + 1):
                if step:
                    byte = raw[step - 1]
                    reply = good[offset:offset + 2]
                    offset += 2
                    if len(prefix) == capacity:
                        self.assertEqual(reply, bytes([0, byte]))
                        rejected.add(byte)
                    else:
                        self.assertEqual(reply, b"\1\0")
                        prefix.append(byte)
                        accepted.add(byte)
                size = int.from_bytes(good[offset:offset + 2], "little")
                offset += 2
                self.assertEqual(size, len(prefix))
                self.assertEqual(good[offset:offset + size], prefix)
                offset += size
                self.assertEqual(good[offset:offset + 2], bytes([1, prefix[-1]]) if prefix else bytes(2))
                self.assertEqual(good[offset + 2:offset + 8], bytes(6))
                offset += 8
        self.assertEqual((pos, offset), (len(data), len(good)))
        self.assertEqual(capacities, {0, 1, 2, 7, 31, 32, 257})
        self.assertEqual(accepted, set(range(256)))
        self.assertEqual(rejected, accepted)

    def test_controls_cannot_disappear(self):
        source = fixture.sources(native.ROOT / "profiles/buffer")["fixed.rs"]
        self.assertEqual(len({source, *fixture.controls(source)}), 3)
        for data in (b"", source * 2):
            with self.assertRaises(ValueError):
                list(fixture.controls(data))
        with patch.object(fixture, "cases", return_value=[(1, b"*c")]), self.assertRaises(ValueError):
            fixture.corpus()

    def test_no_extra_or_redirected_native_units(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "crate"
            folder.mkdir()
            for name in fixture.RUST:
                (folder / name).write_bytes(b"// fixture")
            self.assertEqual(set(fixture.sources(folder)), set(fixture.RUST))
            (folder / "extra.rs").write_bytes(b"// unexpected")
            with self.assertRaises(ValueError):
                fixture.sources(folder)
            (folder / "extra.rs").unlink()
            (root / "alias").symlink_to(folder)
            with self.assertRaises(ValueError):
                fixture.sources(root / "alias")
            (folder / "fixed.rs").unlink()
            with self.assertRaises(ValueError):
                fixture.sources(folder)
            (folder / "fixed.rs").symlink_to(folder / "corpus.rs")
            with self.assertRaises(ValueError):
                fixture.sources(folder)

    def test_measurement_scope_and_consumer_independence(self):
        scope = dict(subject="a" * 64, corpus="b" * 64, expected="c" * 64, **fixture.COUNTS)
        observed = {name: scope for name in ("buffer.model", "buffer.rust", "buffer.controls")}
        fixture.validate(observed)
        for phase in observed:
            with self.assertRaises(ValueError):
                fixture.validate({k: v for k, v in observed.items() if k != phase})
            for key in scope:
                with self.assertRaises(ValueError):
                    fixture.validate(observed | {phase: scope | {key: False}})
        with self.assertRaises(ValueError):
            fixture.validate({name: scope | {"rejected": 0} for name in observed})
        paths = {f"lean/{name}.lean" for name in fixture.MODEL} | {"tools/fixed_buffer.py"}
        paths.update("profiles/buffer/" + name for name in fixture.RUST)
        self.assertTrue(paths.isdisjoint(native.CONSUMER_INPUTS))
