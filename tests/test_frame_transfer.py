"""Two independent owners change together only after a complete valid nested transfer."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import frame_transfer as transfer, r0, whole_append  # noqa: E402
from tools.field_sequence import frame  # noqa: E402


class Transfers(unittest.TestCase):
    def test_outer_precedence_and_no_write(self):
        for raw, tag in ((b"", 0), (b"\x00", 0), (b"\xfe\xff", 1), (b"\xff\xff", 1),
                         (b"\xfd\xff", 2), (b"\x02\x00\xff", 2)):
            self.assertEqual(transfer.step(1, 0, b"x", raw), ((tag, 0, 0), b"x", raw))

    def test_nested_fault_precedes_capacity_even_when_sibling_can_supply_a_missing_byte(self):
        for bad, tag in ((b"\x00", 3), (b"\xfe\xff", 4), (b"\x01\x00", 5)):
            nested = frame(b"") + frame(bad) + frame(b"")
            raw = frame(nested) + frame(b"\xfe\xff")
            result = transfer.step(1, 1, b"x", raw)
            self.assertEqual(result, ((tag, 0, 4), b"x", raw))
            self.assertNotEqual(result, transfer.step(1, 1, b"x", raw, "zeroDepth"))
            self.assertNotEqual(result, transfer.step(1, 1, b"x", raw, "scanTail"))

    def test_success_advances_only_one_frame(self):
        first, second = frame(b"x"), frame(b"y")
        tail = frame(second)
        raw = frame(first) + tail
        status, view, cursor = transfer.step(8, 0, b"--", raw)
        self.assertEqual((status, view, cursor), ((7, 0, 0), b"--" + first, tail))
        self.assertEqual(transfer.step(8, 0, view, cursor), ((7, 0, 0), b"--" + first + second, b""))
        for mode in ("retain", "copyTail"):
            wrong = transfer.step(8, 0, b"--", raw, mode)
            self.assertEqual(status, wrong[0])
            self.assertNotEqual((view, cursor), wrong[1:])

    def test_no_room_means_same_cursor_and_same_data(self):
        body = frame(b"x")
        raw = frame(body) + b"\x00"
        denied = transfer.step(4, 0, b"ab", raw)
        self.assertEqual(denied, ((6, 0, 0), b"ab", raw))
        self.assertEqual(transfer.step(4, 0, *denied[1:]), denied)
        self.assertEqual(transfer.step(8, 0, *denied[1:]), ((7, 0, 0), b"ab" + body, b"\x00"))
        leak = transfer.step(4, 0, b"ab", raw, "consumeOnFull")
        self.assertEqual(leak[:2], denied[:2])
        self.assertEqual(leak[2], b"\x00")

    def test_zero_and_largest_payload(self):
        self.assertEqual(transfer.step(0, 255, b"", frame(b"") * 2), ((7, 0, 0), b"", frame(b"")))
        maximum = frame(frame(b"x" * 65531))
        self.assertEqual(transfer.step(32, 0, b"", maximum), ((6, 0, 0), b"", maximum))
        overflow = frame(b"x" * 65534)
        self.assertEqual(transfer.step(32, 0, b"", overflow), ((1, 0, 0), b"", overflow))

    def test_unsupported_caller_and_ambiguous_locals(self):
        raw = transfer.materials()["transfer.rs"]
        for code in (raw + b"fn fake() {}", raw.replace(b"output", b"input"),
                     raw.replace(b"frame", b"depth"), raw.replace(b"depth", b"append"),
                     raw.replace(b"field::parse", b"shadow::parse"),
                     raw.replace(b"frame.payload", b"output.as_slice()"),
                     raw.replace(b"&mut &[u8]", b"&mut &mut [u8]"),
                     raw.replace(b"Failure::Nested", b"Failure::Outer"),
                     raw.replace(b"return Err", b"return Ok"), b"/*" + raw + b"*/"):
            with self.assertRaises(r0.SourceError):
                transfer.Parser(code).project()
        with self.assertRaises(r0.SourceError) as raised:
            transfer.Parser(raw + b" " * r0.MAX_SOURCE)
        self.assertEqual(raised.exception.kind, "INCONCLUSIVE")

    def test_source_spans_bind_actual_uses(self):
        raw = transfer.materials()["transfer.rs"]
        for name, code in transfer.variants(raw):
            term, bindings = transfer.Parser(code).project()
            self.assertEqual({k for k, v in term.items() if v},
                             {name} if name in transfer.FIELDS else set())
            self.assertEqual(len(bindings), 4)
            for identifier, item in bindings.items():
                for start, end in [item["span"], *item["uses"]]:
                    self.assertEqual(code[start:end], identifier.encode("ascii"))
        term, bindings = transfer.Parser(raw.replace(b"depth", b"level")).project()
        self.assertFalse(any(term.values()))
        self.assertEqual(bindings["level"]["role"], "depth")
        self.assertEqual(len(bindings["level"]["uses"]), 1)

    def test_malformed_input_is_not_a_nested_error(self):
        for args in ((True, 1, b"", b""), (2, 1, b"abc", b""), (8, -1, b"", b""),
                     (2, 256, b"", b""), (4, True, b"", b""), (1, 1, b"", None),
                     (1, 1, b"", b"", "fallback")):
            with self.assertRaisesRegex(ValueError, "invalid"):
                transfer.step(*args)

    def test_matrix_controls_and_join(self):
        whole = whole_append.current()[0]
        bundle = transfer.prepare(whole)
        scope, _, _, expected, _, _, outputs = bundle
        self.assertEqual((scope["programs"], scope["accepted"]), (151200, 54))
        self.assertEqual(expected.count(b"true"), 54)
        self.assertEqual(scope["cases"], 18457)
        self.assertEqual((scope["pair"], scope["retry"], scope["late_fault"]), (809, 17522, 126))
        self.assertEqual(outputs["original"], outputs["renamed"])
        self.assertEqual(scope["changed"], dict(scanTail=16349, copyTail=1592, zeroDepth=12390,
                                                consumeOnFull=1045, retain=935))
        rows = {whole_append.PHASE: whole, transfer.PHASE: scope}
        with patch.object(transfer, "prepare", return_value=bundle):
            transfer.validate(rows, whole)
            for key, entry in rows.items():
                with self.assertRaisesRegex(ValueError, "stale"):
                    transfer.validate(rows | {key: None}, whole)
                for field in entry:
                    with self.assertRaisesRegex(ValueError, "stale"):
                        transfer.validate(rows | {key: entry | {field: False}}, whole)


if __name__ == "__main__":
    unittest.main()
