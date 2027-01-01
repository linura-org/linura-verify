"""A14 reader regressions over the exact nested scanner transcript."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_binding as binding, field_sequence as scan, native  # noqa: E402


class Payloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (native.ROOT / "profiles/field_wire/binding.rs").read_bytes()
        cls.variants = binding.programs(cls.source)
        cls.transcript, cls.trials, cls.lean, cls.answers, cls.counts = binding.corpus()

    def test_only_exact_caller_and_designated_mutation_sites_project(self):
        for i, code in enumerate(self.variants):
            decision = binding.project(code)
            self.assertEqual(list(decision.values()), [i != j for j in range(1, 6)])
            if i:
                with self.assertRaises(ValueError):
                    binding.programs(code)
        for old, new in ((b".zip(&report.fields)", b".zip(report.fields.iter().rev())"),
                         (b"depth);", b"0);"), (b"observed, []", b"observed, _"),
                         (b"same.then_some", b"(!same).then_some"),
                         (b"got.offset as usize", b"got.offset as u16 as usize")):
            altered = self.source.replace(old, new)
            self.assertNotEqual(altered, self.source)
            with self.assertRaises(ValueError):
                binding.project(altered)
        with self.assertRaises(ValueError):
            binding.project(self.variants[1].replace(binding.GUARDS["depth"], b"true"))

    def test_length_and_terminal_do_not_bind_the_first_field(self):
        case = scan.frame(scan.frame(b"") + b"\x01") + scan.frame(b"")
        report = scan.observe(1, case)
        self.assertEqual(scan.logical(1, case), ([(1, 0, 3), (0, 2, 0)], (0, 0, 4)))
        alternatives = list(binding.probes(report))
        self.assertEqual([key for _, key in alternatives],
                         ["valid", "terminal", "terminal", "terminal", "count", "depth", "offset", "size"])
        for raw, _ in alternatives[-3:]:
            self.assertEqual(len(raw), len(report))
            self.assertEqual(raw[-6:], report[-6:])
            self.assertNotEqual(raw[:8], report[:8])
        self.assertEqual(alternatives[4][0], report[:8] + report[-6:])

    def test_same_report_can_describe_distinct_current_payloads(self):
        a, b = scan.frame(b"aa"), scan.frame(b"bb")
        self.assertEqual(scan.observe(0, a), scan.observe(0, b))
        self.assertNotEqual(a[2:], b[2:])
        self.assertNotEqual(scan.observe(1, a), scan.observe(0, a))

    def test_exact_framing_every_view_and_all_control_answers(self):
        self.assertEqual(self.transcript, scan.corpus()[1])
        self.assertEqual(self.lean[:6], bytes([1, 0, 0, 0, 0, 0]))
        lean, probes, rust = 6, 0, 0
        attempts = 0
        for depth, source in scan.cases():
            fields = scan.logical(depth, source)[0]
            count = self.trials[probes]
            probes += 1
            attempts += count
            for index in range(count):
                size = int.from_bytes(self.trials[probes:probes+2], "little")
                raw = self.trials[probes+2:probes+2+size]
                self.assertEqual(len(raw), size)
                probes += 2 + size
                flags = bytes(answer[rust] for answer in self.answers)
                self.assertEqual(self.lean[lean:lean+6], flags)
                self.assertEqual(flags[0], int(index == 0))
                self.assertEqual(sum(flags), 6 if index == 0 else 1)
                rust += 1
                lean += 6
                if index == 0:
                    self.assertEqual(raw, scan.observe(depth, source))
                    for _, start, n in fields:
                        payload = scan.frame(source[start+2:start+2+n])
                        self.assertEqual(self.lean[lean:lean+len(payload)], payload)
                        for answer in self.answers:
                            self.assertEqual(answer[rust:rust+len(payload)], payload)
                        lean += len(payload)
                        rust += len(payload)
        self.assertEqual(attempts, 73786)
        self.assertEqual((lean, probes), (len(self.lean), len(self.trials)))
        self.assertTrue(all(rust == len(answer) for answer in self.answers))

    def test_controls_cannot_be_omitted_or_exceed_the_packet_budget(self):
        with patch.object(native, "MAX_PACKET", len(self.trials)-1):
            with self.assertRaisesRegex(ValueError, "oversized"):
                binding.corpus()
        with patch.object(binding, "probes", side_effect=lambda packet: [(packet, "valid")]):
            with self.assertRaisesRegex(ValueError, "coverage"):
                binding.corpus()


if __name__ == "__main__":
    unittest.main()
