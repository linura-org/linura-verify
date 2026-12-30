"""F5 byte format, layout checks and measurement linkage."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f5  # noqa: E402


class Encoding(unittest.TestCase):
    def test_instruction_vectors(self):
        code = (b"F4/v1\nimm 15 255\nmov 1 14\nadd 0 1\nsub 7 11\ntrap.overflow\n"
                b"trap.underflow\nble 4 15 1\njump 0\nret 15\n")
        self.assertEqual(f5.encode(code), bytes([
            70, 52, 1, 9, 0,
            0, 15, 255, 0, 1, 225, 0, 0, 2, 16, 0, 0, 3, 183, 0, 0,
            4, 0, 0, 0, 5, 0, 0, 0, 6, 244, 1, 0, 7, 0, 0, 0, 8, 15, 0, 0,
        ]))

    def test_maximum_frame_and_offset(self):
        body = b"jump 65533\n" + b"trap.overflow\n" * 65533 + b"ret 0\n"
        raw = f5.encode(b"F4/v1\n" + body)
        self.assertEqual(len(raw), 5 + 65535 * 4)
        self.assertEqual(raw[:9], bytes([70, 52, 1, 255, 255, 7, 0, 253, 255]))
        with self.assertRaisesRegex(ValueError, "invalid F5 layout"):
            f5.encode(b"F4/v1\njump 0\n" + body)

    def test_invalid_images_including_unreachable_words(self):
        for body in (b"", b"add 0 0\n", b"ret 0\nret 1\n", b"jump 1\nret 1\n",
                     b"ble 1 0 1\nret 1\n", b"jump 1\nimm 16 255\nret 1\n",
                     b"jump 1\nimm 15 256\nret 1\n", b"jump 1\nret 2\nret 1\n"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                f5.encode(b"F4/v1\n" + body)


class Measurement(unittest.TestCase):
    def setUp(self):
        source = dict(machine="1" * 64, stack="2" * 64, packet="3" * 64, entries=1)
        self.rows = {k: dict(source, parent="6" * 64, checker="4" * 64, binary="5" * 64) for k in f5.PHASES}
        self.rows["f4.replay"] = dict(source, checker="6" * 64)
        f5.validate(self.rows)

    def test_missing_and_mixed_phases(self):
        for phase in self.rows:
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "missing F5"):
                f5.validate({k: v for k, v in self.rows.items() if k != phase})
            for key in self.rows[phase]:
                mixed = self.rows.copy()
                mixed[phase] = dict(mixed[phase], **{key: True if key == "entries" else "0" * 64})
                with self.subTest(phase=phase, key=key), self.assertRaisesRegex(ValueError, "inconsistent F5"):
                    f5.validate(mixed)

    def test_shared_checker_or_empty_identity(self):
        for fields in (dict(checker="6" * 64), dict(binary="")):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "inconsistent F5"):
                f5.validate({k: dict(v, **fields) if k in f5.PHASES else v for k, v in self.rows.items()})


if __name__ == "__main__":
    unittest.main()
