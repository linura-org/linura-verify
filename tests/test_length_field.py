"""Contract boundaries for the checked length field and its measurement controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, length_field as field, native  # noqa: E402


class LengthField(unittest.TestCase):
    def test_exact_read_and_trailing_data(self):
        for short in (b"", b"\xff"):
            self.assertEqual(field.oracle(short), b"\0")
        self.assertEqual(field.oracle(b"\0\0extra"), b"\3\2\0\0\0extra")
        self.assertEqual(field.oracle(b"\1\0ab"), b"\3\3\0\1\0ab")
        self.assertEqual(field.oracle(b"\0\1ab"), b"\2")
        self.assertEqual(field.oracle(b"\2\0a"), b"\2")

    def test_consumed_word_and_error_priority(self):
        last = b"\xfd\xff" + b"x" * 65533
        self.assertEqual(field.oracle(last + b"yz"), b"\3\xff\xff\xfd\xff" + last[2:] + b"yz")
        self.assertEqual(field.oracle(last[:-1]), b"\2")
        for low in (254, 255):
            for rest in (b"", b"a" * 65535):
                self.assertEqual(field.oracle(bytes((low, 255)) + rest), b"\1")

    def test_framing_every_header_and_exact_mutant_disagreements(self):
        inputs, expected, faulty, counts = field.corpus()
        self.assertEqual(counts, [257, 4, 65540, 274])
        start = good = bad = changed = 0
        headers = set()
        for case in field.cases():
            size = int.from_bytes(inputs[start:start + 4], "big")
            self.assertEqual(inputs[start + 4:start + size + 4], case)
            start += 4 + size
            if len(case) == 2:
                headers.add(case)
            result = field.oracle(case)
            self.assertEqual(expected[good:good + len(result)], result)
            good += len(result)
            if case[:2] in (b"\xfe\xff", b"\xff\xff"):
                result = b"\3\2\0\0\0" + case[2:]
                changed += 1
            self.assertEqual(faulty[bad:bad + len(result)], result)
            bad += len(result)
        self.assertEqual((start, good, bad), (len(inputs), len(expected), len(faulty)))
        self.assertEqual((len(headers), changed), (65536, 4))

    def test_control_sites_must_be_unique(self):
        source = (native.ROOT / field.RUST[0]).read_bytes()
        self.assertEqual(len({source, *field.controls(source)}), 3)
        for data in (b"", source * 2):
            with self.assertRaises(ValueError):
                list(field.controls(data))
        self.assertTrue(set((*field.RUST, *field.MODEL)).isdisjoint(native.CONSUMER_INPUTS))

    def test_all_phases_measure_the_same_workload(self):
        scope = dict(subject="a" * 64, corpus="b" * 64, expected="c" * 64, cases=66075)
        rows = {key: scope for key in ("parser.model", "parser.rust", "parser.controls")}
        benchmark.validate_parser(rows)
        for name in rows:
            with self.assertRaises(ValueError):
                benchmark.validate_parser({k: v for k, v in rows.items() if k != name})
            for key in scope:
                with self.assertRaises(ValueError):
                    benchmark.validate_parser(rows | {name: scope | {key: False}})
