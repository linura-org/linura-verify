"""Private F6 register, return-state and clobber regressions."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f6, f6_calling_convention as convention  # noqa: E402


class CallingConventionTests(unittest.TestCase):
    def test_all_original_images_preserve_saved_state(self):
        for name in f6.ENTRIES:
            image = f6.lower(f6.leaf(name))
            returned, saved = convention.audit(image, 6, 2)
            self.assertEqual(returned, f6.interpret(f6.decode(image), 6, 2)[:2])
            self.assertEqual(saved, tuple(convention.initial(6, 2)[key] for key in convention.SAVED))

    def test_same_reply_clobber_is_rejected_by_saved_state(self):
        for name in f6.ENTRIES:
            image = f6.clobber(f6.lower(f6.leaf(name)))
            with self.assertRaises(ValueError):
                convention.audit(image, 6, 2)
            returned, saved = convention.audit(image, 6, 2, changed=True)
            self.assertEqual(returned, f6.interpret(f6.decode(image), 6, 2)[:2])
            self.assertNotEqual(saved[0], convention.initial(6, 2)["bl"])

    def test_complete_domain_and_saved_byte_control(self):
        counts = convention.campaign()
        self.assertEqual(counts, {"add": 65536, "sub": 65536, "wrap": 65536})
        self.assertEqual(sum(counts.values()), f6.PAIRS)
        self.assertEqual(f6.PAIRS, 196608)

    def test_incomplete_or_duplicate_domain_is_rejected(self):
        for entries in (("add", "sub"), ("add", "sub", "sub")):
            with patch.object(f6, "ENTRIES", entries), self.assertRaisesRegex(ValueError, "domain"):
                convention.campaign()
        with patch.object(f6, "PAIRS", 65536), self.assertRaisesRegex(ValueError, "domain"):
            convention.campaign()
        with patch.object(convention, "range", return_value=(0,), create=True):
            with self.assertRaisesRegex(ValueError, "incomplete convention leaf"):
                convention.campaign()
        with patch.object(convention, "range", return_value=(0,) * 256, create=True):
            with self.assertRaisesRegex(ValueError, "out-of-order convention pair"):
                convention.campaign()

    def test_other_failures_cannot_stand_in_for_the_saved_byte(self):
        image = f6.lower(f6.leaf("add"))
        ops = f6.decode(image)
        control = f6.decode(f6.clobber(image))
        with self.assertRaisesRegex(ValueError, "not detected"):
            convention._check_pair(ops, ops, 255, 1)
        # Faulting add returns raw AL=0, DL=1. Replace one lane at a time
        # while retaining the BL clobber and a valid instruction stream.
        for extra in ("left", "zero"):
            with self.assertRaisesRegex(ValueError, "clobber changed reply"):
                convention._check_pair(ops, [*control, extra], 255, 1)
        with patch.object(f6, "clobber", return_value=image):
            with self.assertRaisesRegex(ValueError, "wrong clobber image"):
                convention.campaign()
        before = convention.initial(6, 2)
        after = convention.execute(f6.clobber(image), 6, 2)
        with self.assertRaises(convention.SavedByteClobber):
            convention._audit_state(before, after)
        for key in ("rip", "rsp", *convention.SAVED[1:]):
            bad = after | {key: after[key] + 1}
            for changed in (True, False):
                with self.assertRaises(ValueError) as caught:
                    convention._audit_state(before, bad, changed=changed)
                self.assertNotIsInstance(caught.exception, convention.SavedByteClobber)

    def test_ret_uses_the_immutable_entry_stack_word(self):
        before = convention.initial(3, 5)
        self.assertNotEqual(before["return_pc"], before["rip"])
        self.assertEqual(before["rsp"] % 8, 0)
        self.assertLess(before["rsp"] + 8, 2**64)
        self.assertLessEqual(before["rip"] + f6.LIMIT, 2**64)
        self.assertIn("return_pc", convention.SAVED)
        for target in (0, before["return_pc"], 2**64 - 1):
            entry = before | {"return_pc": target}
            result = convention._execute(f6.decode(b"\xc3"), entry)
            self.assertEqual(result["rip"], target)
            self.assertEqual(result["rsp"], before["rsp"] + 8)
            self.assertEqual(result["return_pc"], target)
            convention._audit_state(entry, result)
            for change in ({"rip": entry["rip"]}, {"return_pc": target ^ 1},
                           {"return_pc": target ^ 1, "rip": target ^ 1}, {"rsp": entry["rsp"]}):
                with self.assertRaises(ValueError):
                    convention._audit_state(entry, result | change)

    def test_each_upper_portion_survives_byte_writes_and_clobber_controls(self):
        upper = ("rax_upper", "rbx_upper", "rcx_upper", "rdx_upper", "rdi_upper", "rsi_upper")
        self.assertEqual(convention.UPPER, upper)
        self.assertTrue(set(upper).issubset(convention.SAVED))
        before = convention.initial(255, 1)
        self.assertEqual(len({before[k] for k in upper}), 6)
        self.assertTrue(all(0 < before[k] < 2**56 for k in upper))
        for name in f6.ENTRIES:
            image = f6.lower(f6.leaf(name))
            for changed, code in ((False, image), (True, f6.clobber(image))):
                after = convention.execute(code, 255, 1)
                self.assertEqual(after["rip"], before["return_pc"])
                self.assertEqual(after["return_pc"], before["return_pc"])
                self.assertEqual(after["rsp"], before["rsp"] + 8)
                for key in upper:
                    self.assertEqual(after[key], before[key])
                    for bit in (0, 55):
                        bad = after | {key: after[key] ^ (1 << bit)}
                        with self.assertRaisesRegex(ValueError, key) as caught:
                            convention._audit_state(before, bad, changed=changed)
                        self.assertNotIsInstance(caught.exception, convention.SavedByteClobber)

    def test_bad_operands_and_incomplete_campaign_fail_closed(self):
        with self.assertRaises(ValueError):
            convention.initial(256, 0)
        with self.assertRaises(ValueError):
            convention.audit(f6.lower(f6.leaf("add")), -1, 0)
        with self.assertRaises(ValueError):
            convention.execute(b"\x00", 0, 0)


if __name__ == "__main__":
    unittest.main()
