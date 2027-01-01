"""A14 report recovery. A terminal match cannot validate the ordered field prefix."""

from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence as scan, field_wire as wire, linked_scanner, native  # noqa: E402
from tools import field_binding, result_patterns, terminal_wire  # noqa: E402


class ReportWire(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files, _, subject = scan.subject_inputs(native.ROOT)
        cls.source = files["repeated.rs"]
        _, packet, decisions, _, details = result_patterns.prepare(files, subject)
        cls.terminal = terminal_wire.prepare(files, details, packet, decisions)[-1]
        cls.link = linked_scanner.prepare(files, subject)[-1]
        cls.scope, cls.units, cls.controls, _ = wire.prepare(files, cls.terminal)
        cls.payloads = field_binding.prepare(files, cls.scope, scan.corpus()[0], cls.units["transcript"])[0]

    def test_exact_recovered_values(self):
        decisions, probes, packets, reports = json.loads(self.units["lean"])
        self.assertEqual(json.loads(self.units["rust"]), [packets, reports])
        self.assertEqual((len(decisions), sum(decisions), decisions[0]), (32, 1, True))
        self.assertEqual((len(probes), len(packets), len(reports)), (7, 31, 16153))
        self.assertEqual(self.units["transcript"], scan.corpus()[1])
        self.assertEqual((self.scope["fields"], self.scope["bytes"]), (4313, 131422))
        self.assertEqual(sum(len(fields) for fields, _ in reports), 4313)
        self.assertEqual(len(reports[-3][0]), 256)
        self.assertEqual(reports[-3][0][-1], [0, 510, 0])
        self.assertEqual(reports[-3][1], [4, 0, 512])

    def test_nested_error_keeps_only_the_consumed_prefix(self):
        # The valid sibling at offset 5 must not erase the child fault.
        data = scan.frame(scan.frame(b"") + b"\x01") + scan.frame(b"")
        self.assertEqual(scan.logical(1, data), ([(1, 0, 3), (0, 2, 0)], (0, 0, 4)))
        self.assertEqual(scan.observe(1, data), bytes.fromhex(
            "03 01 00000000 0300 03 00 02000000 0000 00 00 04000000"))
        self.assertEqual(scan.logical(1, data, ignore=True)[0][-1], (1, 5, 0))

    def test_complete_source_projection(self):
        variants = dict(wire.variants(self.source))
        self.assertEqual(variants[wire.STANDARD], self.source)
        self.assertEqual(len(set(variants.values())), 32)
        for choice in product((False, True), repeat=5):
            self.assertEqual(wire.project(wire.loop(choice)), choice)
        loop = wire.loop(wire.STANDARD)
        for old, new in ((b"view.payload.len()", b"view.offset"), (b".offset", b".size"),
                         (b"3, view.depth", b"3, 0"), (b"unwrap()", b"unwrap_or(0)"),
                         (b"report.fields", b"report.fields.into_iter().skip(1)"),
                         (b"assert!", b"debug_assert!"), (b"to_le_bytes", b"to_ne_bytes")):
            changed = loop.replace(old, new)
            self.assertNotEqual(changed, loop)
            with self.assertRaisesRegex(ValueError, "unsupported field loop"):
                wire.project(changed)
        with self.assertRaisesRegex(ValueError, "unreviewed result caller"):
            list(wire.variants(self.source.replace(b"terminal(report.end)", b"terminal(Ok(0))")))

    def test_order_and_endianness_each_preserve_terminal_bytes(self):
        reports = [scan.logical(d, s) for d, s in scan.cases()]
        expected = [scan.observe(d, s) for d, s in scan.cases()]
        for i, (_, edited, count) in enumerate(self.controls):
            self.assertEqual(count, (595, 595, 1767)[i])
            start = changed = 0
            for record in expected:
                end = start + len(record)
                self.assertEqual(edited[end-6:end], record[-6:])
                changed += edited[start:end] != record
                start = end
            self.assertEqual((start, changed), (len(edited), count))
        for index in (3, 4):
            unchecked = tuple(index != i for i in range(5))
            self.assertEqual(wire.mutate(reports, expected, unchecked), (self.units["transcript"], 0))

    def test_widths_and_no_loss_at_boundaries(self):
        current = wire.STANDARD
        self.assertEqual(wire.field_bytes(current, 255, 0x12345678, 0x4321),
                         [3, 255, 120, 86, 52, 18, 33, 67])
        self.assertEqual(wire.field_bytes(current, 0, 2**32-1, 65535), [3, 0] + [255]*6)
        for offset, size, index in ((2**32, 7, 3), (8, 65536, 4)):
            self.assertIsNone(wire.field_bytes(current, 2, offset, size))
            flags = tuple(i != index for i in range(5))
            self.assertEqual(wire.field_bytes(flags, 2, offset, size),
                             wire.field_bytes(current, 2, offset % 2**32, size % 65536))

    def test_reject_all_proper_prefixes_and_trailing_data(self):
        answers = dict(wire.packets())
        complete = bytes.fromhex("03 01 04030201 fffe 03 00 04000000 0000 02 01 06000000")
        self.assertEqual(answers[complete], ([[1, 0x01020304, 0xfeff], [0, 4, 0]], [2, 1, 6]))
        for end in range(len(complete)):
            self.assertIsNone(answers[complete[:end]])
        self.assertIsNone(answers[complete + b"\0"])
        self.assertIsNone(answers[complete[-6:] * 2])

    def test_mixed_measurements_do_not_validate(self):
        rows = {wire.PHASE: self.scope, linked_scanner.PHASE: self.link, terminal_wire.PHASE: self.terminal}
        with self.assertRaisesRegex(ValueError, "unbound scanner payloads"):
            wire.validate(rows)
        rows[field_binding.PHASE] = self.payloads
        wire.validate(rows)
        for key in rows:
            with self.assertRaisesRegex(ValueError, "unbound scanner"):
                wire.validate(rows | {key: rows[key] | {"subject": "0"*64}})


if __name__ == "__main__":
    unittest.main()
