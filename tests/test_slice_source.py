"""Rust syntax coverage, exact byte offsets, distinct guards and stale projection data."""

from dataclasses import replace
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import length_field, native, r0, slice_source as source  # noqa: E402

DATA = (native.ROOT / length_field.RUST[0]).read_bytes()


def extract(code, sig=source.FIELD):
    return source.Extractor(code, sig).extract()


class SliceSource(unittest.TestCase):
    def test_orders_errors_and_recovers_original_offsets(self):
        actual = extract(DATA)
        self.assertEqual([g["failure"] for g in actual["guards"]], [0, 1, 2])
        start, length, consumed, rest, count = actual["outputs"]
        self.assertEqual(start["add"], dict(a=source.lit(0), b=source.lit(2)))
        self.assertEqual(length, actual["guards"][1]["left"])
        self.assertEqual(length, actual["guards"][2]["left"])
        self.assertEqual(consumed["add"], dict(a=length, b=source.lit(2)))
        self.assertEqual(rest["add"], dict(a=start, b=length))
        self.assertEqual(count["sub"], dict(a=actual["guards"][2]["right"], b=length))

    def test_reuse_for_another_signature_and_named_return(self):
        code = DATA.replace(b"Field", b"Frame").replace(b"parse(", b"frame(")
        with self.assertRaises(r0.SourceError):
            extract(code)
        sig = replace(source.FIELD, record="Frame", function="frame")
        code = code.replace(b"let (payload,", b"let (body,")
        code = code.replace(b"payload,\n        consumed,\n        rest,", b"rest, payload: body, consumed,")
        self.assertEqual(extract(code, sig), extract(DATA))
        self.assertEqual(extract(code.split(b"#[cfg(test)]")[0], sig), extract(DATA))
        self.assertEqual(extract(code.replace(b"\n", b"\r\n"), sig), extract(DATA))

    def test_legal_changes_affect_terms_or_priority_unless_copy(self):
        sources, packet, expected, details = source.prepare(DATA, "a" * 64)
        trials = json.loads(packet)
        answers = json.loads(expected)
        self.assertEqual((len(sources), details["matches"], details["mismatches"]), (12, 3, 9))
        self.assertEqual(answers, [True] * 3 + [False] * 9)
        # A local copy disappears during extraction. The indexed expression
        # must reach Lean with a distinct term before normalization.
        self.assertEqual([t == trials[0] for t in trials], [True, True] + [False] * 10)
        self.assertEqual(trials[2]["outputs"][1]["add"]["a"]["byte"]["index"],
                         source.binary("add", source.lit(0), source.lit(0)))
        self.assertEqual([g["failure"] for g in trials[3]["guards"]], [0, 2, 1])
        self.assertEqual(len(trials[-1]["guards"]), 4)
        self.assertEqual(len({json.dumps(t) for t in trials}), 11)
        for malformed in (b"", DATA * 2):
            with self.assertRaises(ValueError):
                source.prepare(malformed, "a" * 64)

    def test_two_chunk_reads_keep_origin_and_require_in_range_constants(self):
        code = DATA.replace(b"let len =", b"let (next, tail) = bytes.split_first_chunk::<3>()"
                            b".ok_or(Error::ShortPayload)?; let len =").replace(
                                b"*header", b"[next[2], header[1]]")
        terms = extract(code)["outputs"][1]["add"]
        second = source.binary("add", source.lit(0), source.lit(2))
        self.assertEqual(terms["a"]["byte"]["index"], source.binary("add", second, source.lit(2)))
        self.assertEqual(terms["b"]["mul"]["a"]["byte"]["index"],
                         source.binary("add", source.lit(0), source.lit(1)))
        for bad in (b"next[3]", b"next[65536]", b"header[2]", b"next[len]", b"tail[0]",
                    b"next[1..2]", b"next[0], next[1]"):
            with self.subTest(bad=bad), self.assertRaises(r0.SourceError):
                extract(code.replace(b"next[2]", bad))

    def test_no_partial_extraction_or_implicit_binding(self):
        for old, new in (
                (b"payload: &'a", b"payload: &'static"), (b"consumed: u16", b"consumed: usize"),
                (b"fn parse", b"unsafe fn parse"), (b"input: &", b"input: &mut "),
                (b"header, bytes", b"header, header"), (b"header, bytes", b"input, bytes"),
                (b"let len", b"let mut len"), (b"let len", b"let u16"),
                (b"let consumed", b"let len"), (b"::<2>", b"::<1>"),
                (b"checked_add(2)", b"checked_add(65536)"), (b"checked_add", b"wrapping_add"),
                (b"*header", b"*bytes"), (b"::from(len)", b"::from(bytes)"),
                (b"::from(len)", b"::from(missing)"), (b"        consumed,", b"        consumed: input,"),
                (b"        rest,", b"        payload,"), (b"        rest,", b""),
                (b"::ShortPayload)?", b"::Other)?"), (b"::ShortPayload)?", b"::ShortPayload)"),
                (b"#[cfg(test)]", b"#[cfg(any())]"), (b"use super::*;", b"use super::*; }"),
                (b"mod tests {", b"mod tests { {"), (b"let len", b"fn helper() {} let len")):
            with self.subTest(old=old, new=new), self.assertRaises(r0.SourceError):
                extract(DATA.replace(old, new))
        for code in (DATA + b"pub fn extra() {}", DATA[:-2], DATA + b"\x00", DATA + b"//! tail",
                     DATA + b"'a", b"/* unsupported */" + DATA):
            with self.subTest(end=code[-14:]), self.assertRaises(r0.SourceError):
                extract(code)

    def test_resource_limits_and_diagnostics(self):
        with self.assertRaises(r0.SourceError) as caught:
            extract(DATA + b"\xff")
        self.assertEqual(caught.exception.offset, len(DATA))
        indexed = DATA.replace(b"*header", b"[header[0], header[1]]")
        copies = b"".join(f"let v{i} = len;\n".encode() for i in range(source.MAX_BINDINGS - 4))
        at_limit = indexed.replace(b"let consumed", copies + b"let consumed")
        self.assertEqual(extract(at_limit), extract(indexed))
        extra = b"".join(f"let v{i} = len;\n".encode() for i in range(source.MAX_BINDINGS))
        for code in (DATA + b" " * r0.MAX_SOURCE, DATA.replace(b"let consumed", extra + b"let consumed"),
                     at_limit.replace(b"let consumed", b"let more = len; let consumed")):
            with self.assertRaises(r0.SourceError) as caught:
                extract(code)
            self.assertEqual(caught.exception.kind, "INCONCLUSIVE")

    def test_stale_controls_counts_and_subject_cannot_supply_phase(self):
        subject = source.replay.identity(length_field.input_files(native.ROOT))
        details = source.prepare(DATA, subject)[3]
        rows = {"parser.model": dict(subject=subject), "parser.correspondence": details}
        source.validate(rows)
        for key in details:
            with self.assertRaises(ValueError):
                source.validate(rows | {"parser.correspondence": details | {key: None}})
        for key in rows:
            with self.assertRaises(ValueError):
                source.validate({k: v for k, v in rows.items() if k != key})
        with self.assertRaises(ValueError):
            source.validate(rows | {"parser.model": dict(subject="b" * 64)})
        # A jointly substituted model and projection cannot supply local inputs.
        stale = "b" * 64
        with self.assertRaisesRegex(ValueError, "stale parser scope"):
            source.validate({"parser.model": dict(subject=stale),
                             "parser.correspondence": source.prepare(DATA, stale)[3]})
