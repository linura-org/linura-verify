"""B1 transfer and two-buffer rollback controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, owner_move, owner_program, r0  # noqa: E402


class Movement(unittest.TestCase):
    def setUp(self):
        self.raw = (native.ROOT / "profiles/transfer/movement.rs").read_bytes()

    def test_exact_receiver_and_lexical_binding(self):
        parser = owner_move.Parser
        self.assertTrue(all(parser(self.raw).extract().values()))
        self.assertEqual(parser(self.raw).extract(), parser(self.raw.replace(b"value", b"item")).extract())
        for old, new in ((b"target.push(value)", b"target.push(other)"),
                         (b"source.pop()", b"target.pop()"),
                         (b"source.push(rejected)", b"target.push(rejected)"),
                         (b"value", b"target"), (b"rejected", b"value"),
                         (b"is_ok()", b"is_err()")):
            with self.subTest(edit=new), self.assertRaises(r0.SourceError):
                parser(self.raw.replace(old, new)).extract()
        with self.assertRaises(r0.SourceError):
            parser(self.raw + b"fn fake() {}").extract()

    def test_all_effects_are_individually_visible(self):
        for key, (original, changed) in owner_move.SITES.items():
            code = self.raw.replace(original, changed)
            fields = owner_move.Parser(code).extract()
            self.assertEqual([k for k in fields if not fields[k]], [] if key == "rename" else [key])
        both = self.raw.replace(b"Outcome::Full", b"Outcome::Moved").replace(
            b"target.push(value)", b"source.push(value)")
        fields = owner_move.Parser(both).extract()
        self.assertEqual([k for k in fields if not fields[k]], ["toTarget", "onFull"])

    def test_empty_precedes_full_and_restoration_has_no_early_drop(self):
        observe = owner_move.observe
        self.assertEqual(observe(0, 0, 0, 0, [1], "original"), bytes([0, 0, 0, 0]))
        self.assertEqual(observe(1, 0, 1, 0, [1], "original"), bytes([1, 1, 1, 0, 0, 1]))
        self.assertEqual(observe(1, 0, 1, 0, [1], "restore"), bytes([1, 0, 0, 1, 1]))
        self.assertEqual(observe(1, 1, 1, 1, [1], "original"), bytes([1, 1, 1, 1, 2, 0, 1, 2]))

    def test_return_paths_keep_distinct_order(self):
        # The source spans 1,2. Target starts with 3. Move 2 and return it, then reject 3.
        record = owner_move.observe(2, 2, 2, 1, [1, 0, 0], "original")
        self.assertEqual(record, bytes([2, 1, 1, 2, 3, 2, 0,
                                        2, 2, 1, 2, 1, 3, 0,
                                        1, 2, 1, 2, 1, 3, 0, 2, 1, 3]))
        for args in ((1, 0, 2, 0, []), (128, 128, 128, 128, []), (0, 0, 0, 0, [2])):
            with self.assertRaises(ValueError):
                owner_move.observe(*args, "original")

    def test_scope_and_controls_in_the_original_provider_context(self):
        _, _, outputs, _, _, _, details = owner_move.prepare()
        self.assertEqual(outputs["original"], outputs["rename"])
        self.assertEqual(len(set(outputs.values())), 6)
        self.assertEqual((details["cases"], details["actions"], details["tokens"]), (1818, 4210, 5383))
        self.assertEqual((details["pairs"], details["accepted"]), (84, 6))
        rows = {owner_move.PHASE: details, owner_program.PHASE: {"projection": details["provider"]}}
        owner_move.validate(rows)
        for key in ("subject", "provider", "tokens", "changes", "pairs", "accepted"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "detached transfer"):
                owner_move.validate(rows | {owner_move.PHASE: details | {key: None}})
        with self.assertRaisesRegex(ValueError, "detached transfer"):
            owner_move.validate(rows | {owner_program.PHASE: {}})


if __name__ == "__main__":
    unittest.main()
