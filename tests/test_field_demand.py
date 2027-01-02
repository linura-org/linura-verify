"""A13 demand must identify the next field boundary under exact-prefix growth."""

import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_demand as demand, length_field, native  # noqa: E402


class Demand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = demand.prepare()
        cls.info, cls.inputs, cls.codes, cls.expected, cls.streams = cls.prepared

    def test_exact_caller_and_all_provider_decisions(self):
        forms = [demand.project(code) for code in self.codes]
        self.assertTrue(all(forms[0].values()))
        self.assertEqual(len(set(self.codes)), 5)
        for key, form in zip(demand.ARMS, forms[1:], strict=True):
            self.assertEqual(form, {name: name != key for name in demand.ARMS})
        self.assertEqual(self.info["combinations"], 60)
        self.assertEqual(self.info["approved"], 3)
        decisions = self.expected[:60]
        self.assertEqual(sum(decisions), 3)
        self.assertEqual(sum(decisions[::5]), 3)
        self.assertEqual(decisions[0], 1)
        self.assertEqual(len(self.expected), 60 + 15 * length_field.CASE_COUNT)
        self.assertLessEqual(len(self.expected), native.MAX_PACKET)

    def test_no_hidden_or_incomplete_selector(self):
        original, changed = self.codes[:2]
        for case in (None, b"", bytearray(original), b"x" * (demand.a4.MAX_CRATE + 1),
                     original + b"\n", b"/*" + original + b"*/" + changed,
                     original.replace(b"input[0]", b"input[1]"),
                     changed.replace(*demand.ARMS["body"])):
            with self.assertRaises(ValueError):
                demand.project(case)
        with self.assertRaisesRegex(ValueError, "baseline"):
            list(demand.variants(changed))

    def test_word_boundaries_and_partial_reads(self):
        for stop in (2, 3, 4, 255, 256, 257, 65535, 65536, 65537):
            for size in (0, 1, 2, stop - 1, stop, stop + 1):
                signal = demand.signal(size, stop)
                if size < 2:
                    self.assertEqual(signal, (0, 2 - size))
                elif stop > 65535:
                    self.assertEqual(signal, (1, 0))
                elif size < stop:
                    self.assertEqual(signal, (0, stop - size))
                else:
                    self.assertEqual(signal, (2, stop))
                self.assertTrue(demand.receive(size, stop, None, signal))

    def test_retry_after_every_prefix(self):
        for data in (b"\x00\x00trailing", b"\x03\x00abc\x00\x00", b"\xff\xffbody",
                     b"\x02\x01" + bytes(range(256)) + b"ab"):
            stop = 2 + int.from_bytes(data[:2], "little")
            for size in range(len(data) + 1):
                tag, n = demand.signal(size, stop)
                result = length_field.oracle(data[:size])
                self.assertEqual(tag, (0, 1, 0, 2)[result[0]])
                if tag == 0:
                    self.assertGreater(n, 0)
                    for extra in range(n):
                        self.assertEqual(demand.signal(size + extra, stop), (0, n - extra))
                    if size >= 2:
                        self.assertEqual(demand.signal(size + n, stop), (2, size + n))
                else:
                    self.assertEqual(demand.signal(len(data), stop), (tag, n))

    def test_conditional_faults_remain_effective(self):
        baseline, *variants = self.streams
        count = length_field.CASE_COUNT
        self.assertEqual(baseline[::4], bytes([1]) * count)
        self.assertEqual(self.info["changed"], dict(header=256, overflow=4, body=7, success=274))
        self.assertEqual(self.info["failed_retries"], dict(header=65818, overflow=2, body=15, success=274))
        for key, other in zip(demand.ARMS, variants, strict=True):
            self.assertEqual(len(other), len(baseline))
            differences = sum(other[i+1:i+4] != baseline[i+1:i+4] for i in range(0, len(other), 4))
            self.assertEqual(differences, self.info["changed"][key])
            self.assertEqual(other[::4].count(0), self.info["failed_retries"][key])

    def test_measurement_requires_complete_provider_and_current_inputs(self):
        scope = self.info["parser"]
        self.assertEqual(hashlib.sha256(self.inputs["fields.bin"]).hexdigest(), scope["corpus"])
        rows = {key: scope for key in ("parser.model", "parser.rust", "parser.controls")}
        rows["parser.correspondence"] = self.info["projection"]
        rows[demand.PHASE] = self.info
        demand.validate(rows)
        with patch.object(demand, "prepare", return_value=self.prepared):
            for key, entry in rows.items():
                with self.assertRaisesRegex(ValueError, "detached"):
                    demand.validate(rows | {key: None})
                for field in entry:
                    with self.assertRaisesRegex(ValueError, "detached"):
                        demand.validate(rows | {key: entry | {field: False}})


if __name__ == "__main__":
    unittest.main()
