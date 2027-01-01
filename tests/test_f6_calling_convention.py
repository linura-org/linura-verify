"""Private F6 register, return-state and clobber regressions."""

from pathlib import Path
import sys
import unittest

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

    def test_bad_operands_and_incomplete_campaign_fail_closed(self):
        with self.assertRaises(ValueError):
            convention.initial(256, 0)
        with self.assertRaises(ValueError):
            convention.audit(f6.lower(f6.leaf("add")), -1, 0)
        with self.assertRaises(ValueError):
            convention.execute(b"\x00", 0, 0)


if __name__ == "__main__":
    unittest.main()
