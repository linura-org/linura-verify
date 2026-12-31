"""A compatible replacement still needs its own exact module binding."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a1, relay_contracts as relay  # noqa: E402


class Images(unittest.TestCase):
    def setUp(self):
        # Only the single-edge delta is checked here. The kernel checks the full modules.
        raw = b"Relay/v1\nload 1\nload 2\ntail 2\nload 2\nload 3\ntail 0\n"
        self.images = dict(original=raw, alternate=raw.replace(b"tail 0", b"tail 1"),
                           broken=raw.replace(b"tail 2", b"tail 1"))
        relay.check_images(self.images)

    def test_require_three_bindings_and_one_edit(self):
        for name in relay.IMAGES:
            for replacement in self.images.values():
                if self.images[name] != replacement:
                    with self.subTest(name=name), self.assertRaises(ValueError):
                        relay.check_images(dict(self.images, **{name: replacement}))
            with self.assertRaises(ValueError):
                relay.check_images({k: v for k, v in self.images.items() if k != name})
        for edit in (lambda x: x + b"load 1\nload 2\ntail 2\n", lambda x: x.replace(b"v1", b"v2")):
            with self.assertRaises(ValueError):
                relay.check_images({k: edit(v) for k, v in self.images.items()})
        with self.assertRaises(ValueError):
            relay.check_images(dict(self.images, broken=self.images["broken"].replace(b"load 1", b"load 0")))

    def test_link_measurements_to_parent_and_all_images(self):
        scope = dict(parent="1" * 64, checker="2" * 64, packet="3" * 64, images="4" * 64,
                     expected="5" * 64, pairs=6 * a1.PAIRS)
        rows = {name: scope for name in relay.PHASES}
        rows.update({name: dict(checker=scope["parent"]) for name in ("a3.replay", "a3.integration")})
        relay.validate(rows)
        for key in rows:
            with self.subTest(key=key), self.assertRaises(ValueError):
                relay.validate({k: v for k, v in rows.items() if k != key})
        for key in scope:
            change = dict(scope, **{key: "0" * 64 if key != "pairs" else True})
            with self.subTest(field=key), self.assertRaises(ValueError):
                relay.validate(rows | {"relay.controls": change})
        for change in (dict(parent="9" * 64), dict(checker=scope["parent"]), dict(pairs=5 * a1.PAIRS)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                relay.validate(rows | {k: dict(scope, **change) for k in relay.PHASES})


class Observations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = relay.oracle()
        cls.report = dict(root="Replay.relay", providers=["propext"], axioms=["propext"])

    def test_multiple_calls_and_changed_intermediate(self):
        self.assertEqual(relay.audit(self.report, self.corpus),
                         dict(inputs=[8, 5], intermediate=[5, 3], minimum=5, maximum=8,
                              changed_maximum=2, actual=0, expected=3))
        self.assertEqual(self.corpus[2*a1.PAIRS:3*a1.PAIRS], self.corpus[3*a1.PAIRS:4*a1.PAIRS])
        # Swapping these inputs hides this particular error.
        self.assertEqual(self.corpus[5*256+8::a1.PAIRS], bytes([5, 8, 3, 3, 8, 3]))
        self.assertEqual(self.corpus[255*256::a1.PAIRS], bytes([0, 255, 255, 255, 0, 0]))

    def test_missing_proof_or_wrong_witness(self):
        for field in ("root", "providers", "axioms"):
            with self.assertRaises(ValueError):
                relay.audit({k: v for k, v in self.report.items() if k != field}, self.corpus)
        for change in (dict(root="Replay.relayProviders"), dict(axioms=["sorryAx"]), dict(providers=["unknown"])):
            with self.assertRaises(ValueError):
                relay.audit(dict(self.report, **change), self.corpus)
        for i in range(len(relay.EXPORTS)):
            corrupted = bytearray(self.corpus)
            corrupted[i * a1.PAIRS + 8 * 256 + 5] ^= 1
            with self.assertRaisesRegex(ValueError, "witness"):
                relay.audit(self.report, corrupted)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            relay.audit(self.report, self.corpus[:-1])


if __name__ == "__main__":
    unittest.main()
