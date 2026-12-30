"""Independent instruction decoding and register-machine differential checks."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f4, native  # noqa: E402


def decode(body):
    return f4.decode(b"F4/v1\n" + body.encode("ascii"))


class Machine(unittest.TestCase):
    def test_checked_and_wrapping_arithmetic(self):
        checked = decode("add 0 1\ntrap.overflow\nret 0\n")
        wrapping = decode("add 0 1\nret 0\n")
        subtract = decode("sub 0 1\ntrap.underflow\nret 0\n")
        for a, b in ((0, 0), (0, 255), (1, 254), (254, 2), (255, 255)):
            self.assertEqual(f4.interpret(checked, a, b), (1, 0) if a+b >= 256 else (0, a+b))
            self.assertEqual(f4.interpret(wrapping, a, b), (0, (a+b) % 256))
            self.assertEqual(f4.interpret(subtract, a, b), (2, 0) if a < b else (0, a-b))

    def test_first_fault_and_replaced_flag(self):
        body = "mov 15 0\nsub 15 1\ntrap.underflow\nadd 0 1\ntrap.overflow\nret 0\n"
        self.assertEqual(f4.interpret(decode(body), 254, 255), (2, 0))
        self.assertEqual(f4.interpret(decode(body), 255, 254), (1, 0))
        late = decode("add 0 1\nimm 0 9\nmov 1 0\ntrap.overflow\nret 0\n")
        self.assertEqual(f4.interpret(late, 254, 2), (1, 0))
        cleared = decode("add 0 1\nimm 1 0\nsub 0 1\ntrap.underflow\nret 0\n")
        self.assertEqual(f4.interpret(cleared, 254, 2), (0, 0))

    def test_guard_does_not_execute_both_arms(self):
        code = decode("ble 0 1 2\nimm 2 42\njump 3\nmov 2 1\nadd 2 0\ntrap.overflow\nret 2\n")
        self.assertEqual(f4.interpret(code, 254, 2), (0, 42))
        self.assertEqual(f4.interpret(code, 127, 127), (0, 254))
        self.assertEqual(f4.interpret(code, 128, 128), (1, 0))
        self.assertEqual(f4.interpret(code, 0, 255), (0, 255))

    def test_bad_operands_and_targets_even_in_skipped_code(self):
        for bad in ("ret -1", "ret 16", "ret 01", "mov 1", "add 1  2", "imm 0 256",
                    "jump 1", "ble 0 1 1", "jump 1\nret 16", "call 0", "trap.other"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                decode(bad + "\nret 0\n")
        for data in (b"", b"F4/v1\n", b"F4/v1\nret 0", b"F4/v2\nret 0\n",
                     b"F4/v1\nadd 0 1\n", b"F4/v1\nret 0\r\n"):
            with self.assertRaises(ValueError):
                f4.decode(data)

    def test_replay_needs_every_entry_and_the_checked_witness(self):
        self.assertNotIn("tools/f4.py", native.CONSUMER_INPUTS)
        names = ["credit", "remaining"]
        rows = [dict(entry=name, axioms=["propext"]) for name in names]
        report = dict(entries=rows, hoisted=["propext"])
        f4.audit(report, names)
        for change in (dict(entries=[]), dict(entries=rows[::-1]), dict(entries=[rows[0]] * 2),
                       dict(hoisted=["Classical.choice"]), dict(approval=True),
                       dict(entries=[rows[0], dict(rows[1], axioms=["Quot.sound"])])):
            with self.assertRaises(ValueError):
                f4.audit(report | change, names)
