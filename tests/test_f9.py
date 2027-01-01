"""Guarded source composition, including the distinction between overflow and withdrawal."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f5, f6, f6_calling_convention as abi, f9, gather_numerics as g2  # noqa: E402
from tools import isolate, native, replay  # noqa: E402


class Gather(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = {k: f6.lower(f6.leaf(k)) for k in f6.ENTRIES}
        cls.scope, cls.source, cls.reference, cls.upstream = f9.measurement(native.ROOT, "a" * 40)

    def test_exact_operands_and_short_circuit(self):
        for x, y, expected in ((127, 1, bytes([0, 255, 255])), (127, 2, bytes([2, 0, 0])),
                               (128, 1, bytes([1, 0, 1])), (255, 255, bytes([1, 0, 253]))):
            trace = []

            def invoke(site, name, left, right):
                trace.append((site, name, left, right))
                return f9.registers(f6.decode(self.images[name]), name, left, right)

            self.assertEqual(f9.mix(invoke, x, y), expected)
            calls = [(0, "wrap", x, x), (1, "wrap", (2*x) % 256, y), (2, "add", x, x)]
            if x < 128:
                calls.append((3, "add", 2*x, y))
            self.assertEqual(trace, calls)
        self.assertEqual([self.reference[::3].count(i) for i in range(3)], [16512, 32768, 16256])

    def test_no_result_on_unavailable_call_or_withdrawal(self):
        for lost in range(4):
            visits = []

            def invoke(site, name, left, right):
                visits.append(site)
                return None if site == lost else (0, 0)

            self.assertIsNone(f9.mix(invoke, 0, 0))
            self.assertEqual(visits, list(range(lost + 1)))
        for key in ("wrap", "add"):
            args = (key, 128, 128, self.images[key], self.scope)
            self.assertEqual(f9.simulate(*args), (0, int(key == "add")))
            for mode in ("revoked", "expired", "stale"):
                self.assertIsNone(f9.simulate(*args, **{mode: True}))

    def test_saved_register_failure_survives_equal_replies(self):
        for key in ("wrap", "add"):
            changed = f6.clobber(self.images[key])
            ops = f6.decode(changed)
            self.assertEqual(f6.interpret(ops, 8, 201)[:2],
                             f9.registers(f6.decode(self.images[key]), key, 8, 201))
            with self.assertRaises(abi.SavedByteClobber):
                f9.registers(ops, key, 8, 201)
            with self.assertRaises(ValueError):
                f9.simulate(key, 8, 201, changed, self.scope)
            for address in (False, -1, 1 << 64):
                with self.assertRaisesRegex(ValueError, "entry address"):
                    abi.audit_at(ops, 8, 201, address)

    def test_projects_the_live_gather_function(self):
        full = (native.ROOT / g2.RUST).read_bytes()
        self.assertEqual(f9.project(full), self.source)
        self.assertEqual(f9.project(self.source), self.source)
        alternate = self.source.replace(b"fn mix", b"fn  mix").replace(b"x.wrapping_add(x)", b"x.wrapping_mul(2)")
        for hidden in (b"/*\n" + self.source + b"*/\n", b"#[cfg(any())]\n" + self.source,
                       b'const NOTE: &str = r#"' + self.source + b'"#;\n'):
            with self.subTest(hidden=hidden[:16]), self.assertRaisesRegex(ValueError, "G2 prelude"):
                f9.project(full.replace(self.source, hidden + alternate))
        for bad in (bytearray(full), full + b" " * f9.a4.MAX_CRATE):
            with self.assertRaisesRegex(ValueError, "G2 source"):
                f9.project(bad)

    def test_no_malformed_lane_or_producer_substitution(self):
        for bad in (True, -1, 256, 1.0):
            for pair in ((bad, 0), (0, bad)):
                with self.assertRaisesRegex(ValueError, "operand"):
                    f9.mix(lambda *_: self.fail("dispatched invalid operands"), *pair)
        for result in ((True, 0), (256, 0), (0, 2), (0, 1), b"\0\0"):
            with self.assertRaisesRegex(ValueError, "reply"):
                f9.mix(lambda *_: result, 0, 0)
        self.assertEqual(isolate.OUTPUTS["F9Replay.lean"], ("checked.json", "inventory.json"))
        self.assertTrue(self.source.startswith(b"fn mix("))
        for candidate in (self.source * 2, self.source[:-2], b"fn fake() {}\n" + self.source):
            with self.assertRaises(ValueError):
                f9.project(candidate)
        with self.assertRaisesRegex(ValueError, "corpus size"):
            f9.compare(self.images, self.reference[1:])
        with self.assertRaisesRegex(ValueError, "disagreement"):
            f9.compare(self.images, b"\1" + self.reference[1:])

    def test_exact_cross_campaign_binding(self):
        parents = {k: f5.encode(f6.leaf(k)) for k in f6.ENTRIES}
        base = dict(checker=replay.identity(f6.checker_inputs(native.ROOT)), abi=f6.ABI, pairs=f6.PAIRS,
                    images=replay.identity(self.images), parents=replay.identity(parents),
                    changed=replay.identity({k: f6.clobber(v) for k, v in self.images.items()}))
        rows = (dict.fromkeys(f6.PHASES, base) | dict.fromkeys(g2.PHASES, self.upstream)
                | {f9.PHASE: self.scope})
        f9.validate(rows)
        for key in rows:
            with self.subTest(key=key), self.assertRaises(ValueError):
                f9.validate(rows | {key: None})
        for change in (dict(toolchain="b"*40), dict(outcomes=[65536, 0, 0]), dict(pairs=True),
                       dict(source="1"*64), dict(inventory="2"*64)):
            with self.assertRaisesRegex(ValueError, "unbound F9"):
                f9.validate(rows | {f9.PHASE: self.scope | change})


if __name__ == "__main__":
    unittest.main()
