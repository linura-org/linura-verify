"""F6 byte framing, calling convention, checked substitutions and run identities."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f5, f6, isolate, native  # noqa: E402


class Instructions(unittest.TestCase):
    def test_instruction_vectors_and_scratch(self):
        for name, body in (("add", "00 c8 0f 92 c2"), ("sub", "28 c8 0f 92 c2 00 d2"), ("wrap", "00 c8 b2 00")):
            literal = bytes.fromhex("40 88 f8 40 88 f1 " + body + " b1 00 c3")
            self.assertEqual(f6.lower(f6.leaf(name)), literal)
            self.assertEqual(f6.decode(literal)[-1], "scratch")
            self.assertEqual(f6.decode(f6.clobber(literal))[-1], "saved")
            self.assertEqual(len(f6.clobber(literal)), len(literal))

    def test_all_prefixes_and_trailing_data(self):
        for name in f6.ENTRIES:
            image = f6.lower(f6.leaf(name))
            for length in range(len(image)):
                with self.assertRaises(ValueError):
                    f6.decode(image[:length])
            for bad in (image + b"\xc3", b"\xc3" + image, image[1:], b"\x00\x00\xc3",
                        b"\xb1\x01\xc3", b"\xb1\x00" * 16 + b"\xc3", bytearray(image)):
                with self.assertRaises(ValueError):
                    f6.decode(bad)

    def test_reject_other_f4_programs_including_valid_variants(self):
        good = f6.leaf("add")
        for changed in (good.replace(b"mov 2 0", b"mov 2 1"), good.replace(b"ret 2", b"ret 1"),
                        good.replace(b"overflow", b"underflow"), good.replace(b"add 2 3", b"add 2 2"),
                        good.replace(b"ret", b"jump 0\nret")):
            self.assertTrue(f5.encode(changed))
            with self.assertRaisesRegex(ValueError, "unsupported F6"):
                f6.lower(changed)

    def test_exact_fault_status_and_raw_low_byte(self):
        for name, x, y, al, dl in (("add", 254, 1, 255, 0), ("add", 1, 255, 0, 1),
                                   ("add", 255, 255, 254, 1), ("sub", 0, 1, 255, 2),
                                   ("sub", 0, 255, 1, 2), ("sub", 255, 255, 0, 0),
                                   ("wrap", 2, 255, 1, 0)):
            code = f6.decode(f6.lower(f6.leaf(name)))
            self.assertEqual(f6.interpret(code, x, y), (al, dl, 37))

    def test_same_reply_cannot_cover_clobber(self):
        for name, value in (("add", 8), ("sub", 4), ("wrap", 8)):
            image = f6.lower(f6.leaf(name))
            for saved in (0, 37, 255):
                before = f6.interpret(f6.decode(image), 6, 2, bl=saved)
                after = f6.interpret(f6.decode(f6.clobber(image)), 6, 2, bl=saved)
                self.assertEqual(before, (value, 0, saved))
                self.assertEqual(after, (value, 0, 0))
                self.assertEqual(before == after, saved == 0)


class Replay(unittest.TestCase):
    def setUp(self):
        self.parents = {name: f5.encode(f6.leaf(name)) for name in f6.ENTRIES}
        self.images = {name: f6.lower(f6.leaf(name)) for name in f6.ENTRIES}
        self.changed = {name: f6.clobber(image) for name, image in self.images.items()}
        self.rows = [dict(entry=name, finding="preserved", source=list(self.parents[name]),
                          image=list(self.images[name]), sample=[value, 0, 37], axioms=["propext"])
                     for name, value in (("add", 8), ("sub", 4), ("wrap", 8))]
        f6.audit(self.rows, self.parents, self.images, changed=False)

    def test_stale_findings_and_refutation_cannot_trade_places(self):
        changed = deepcopy(self.rows)
        for row in changed:
            row.update(image=list(self.changed[row["entry"]]), finding="refuted")
            row["sample"][2] = 0
        f6.audit(changed, self.parents, self.changed, changed=True)
        for rows, images, flag in ((self.rows, self.changed, False), (self.rows, self.images, True),
                                   (changed, self.images, True), (changed, self.changed, False)):
            with self.assertRaises(ValueError):
                f6.audit(rows, self.parents, images, changed=flag)

    def test_missing_reordered_wrong_or_unapproved_roots(self):
        for bad in (self.rows[:-1], self.rows[::-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                f6.audit(bad, self.parents, self.images, changed=False)
        for fields in (dict(axioms=["Classical.choice"]), dict(source=list(self.parents["wrap"])),
                       dict(extra=False), dict(sample=[8, False, 37]), dict(sample=[8, 0, 0])):
            with self.assertRaises(ValueError):
                f6.audit([self.rows[0] | fields, *self.rows[1:]], self.parents, self.images, changed=False)

    def test_isolated_worker_and_no_public_entry(self):
        self.assertEqual(isolate.OUTPUTS["F6Replay.lean"], ("checked.json", "inventory.json"))
        self.assertFalse(any("F6" in path or "f6.py" in path for path in native.CONSUMER_INPUTS))
        with self.assertRaises(ValueError):
            f6.compare(self.images, bytes(3 * f6.PAIRS - 1), changed=False)
        with self.assertRaisesRegex(ValueError, "incomplete F6 comparison"):
            f6.expected_stream(dict(reversed(self.images.items())), changed=False)

    def test_measurement_scope(self):
        scope = dict(checker="c" * 64, parents="1" * 64, images="2" * 64, changed="3" * 64,
                     abi=f6.ABI, pairs=196608)
        observed = {name: scope for name in ("f6.replay", "f6.compare", "f6.controls")}
        f6.validate(observed)
        for phase in observed:
            with self.assertRaises(ValueError):
                f6.validate({k: v for k, v in observed.items() if k != phase})
            for key in scope:
                with self.assertRaises(ValueError):
                    f6.validate(observed | {phase: scope | {key: False}})
        for change in (dict(abi="unknown"), dict(pairs=0), dict(changed=scope["images"])):
            with self.assertRaises(ValueError):
                f6.validate({k: scope | change for k in observed})
