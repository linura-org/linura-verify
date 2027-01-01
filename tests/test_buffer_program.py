"""The fixed-byte program tracks scope and effects independently of corpus transcripts."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffer_program as adapter, fixed_buffer as fixture, native, r0  # noqa: E402

FILES = fixture.fixture_sources(fixture.FIXTURE, ())
CODE = FILES["fixed.rs"]
INPUTS = fixture.fixture_inputs(fixture.FIXTURE, native.ROOT)


def extract(code):
    return adapter.Parser(code).extract()


class BufferProgram(unittest.TestCase):
    def test_exact_effects_observed_in_order(self):
        required = dict(fill=0, initial=0, stop="length", throughView=True, fixedIndex=None,
                        rejectWhen="full", onError="incoming",
                        steps=[{"store": {"atPos": "length", "value": "incoming"}},
                               {"advance": {"delta": 1}}])
        self.assertEqual(extract(CODE), required)
        moved = CODE.replace(b"self.len == N", b"N == self.len")
        self.assertEqual(extract(moved), required)
        self.assertEqual(extract(CODE.replace(b"self.len == N", b"self.len >= N")),
                         required | dict(rejectWhen="atLeast"))
        self.assertEqual(extract(CODE.replace(b"self.len == N", b"N > self.len")),
                         required | dict(rejectWhen="below"))
        self.assertEqual(extract(CODE.replace(b"[..self.len]", b"[..1]"))["stop"],
                         {"literal": {"n": 1}})

    def test_parameter_resolution_and_inactive_module(self):
        renamed = CODE.replace(b"N", b"CAP").replace(b"index", b"i").replace(b"value", b"byte")
        self.assertEqual(extract(CODE), extract(renamed))
        self.assertEqual(extract(CODE), extract(CODE.split(b"#[cfg(test)]")[0]))
        self.assertEqual(extract(CODE), extract(CODE.replace(b"\n", b"\r\n")))

    def test_controls_preserve_guard_alternatives_and_fault_identity(self):
        codes, packet, expected, scope = adapter.prepare(CODE, "1" * 64)
        self.assertEqual(len(set(codes)), 15)
        self.assertEqual(json.loads(expected), [True] * 3 + [False] * 12)
        self.assertEqual((scope["accepted"], scope["refused"]), (3, 12))
        programs = json.loads(packet)
        original = programs[0]
        self.assertEqual(programs[1], original | dict(rejectWhen="atLeast"))
        self.assertEqual(programs[2], original)
        self.assertEqual(programs[-2]["steps"], original["steps"][::-1])
        self.assertEqual(programs[-1]["steps"], original["steps"][:1])
        self.assertEqual(len({json.dumps(p) for p in programs}), 14)
        for data in (b"", CODE * 2):
            with self.assertRaises(ValueError):
                adapter.prepare(data, "1" * 64)

    def test_unsupported_effects_fail_before_replay(self):
        for old, new in (
                (b"forbid", b"allow"), (b"[u8; N]", b"[u16; N]"),
                (b"len: usize", b"pub len: usize"), (b"Buffer<N>", b"Buffer<3>"),
                (b"len: 0,", b"len: 256,"), (b"index: usize", b"k: usize"),
                (b"get(index)", b"get(other)"), (b".copied()", b".cloned()"),
                (b"mut self", b"self"), (b"self.len == N", b"self.len == 0"),
                (b"self.len == N", b"self.len <= N"), (b"Err(value)", b"Err(other)"),
                (b"self.len += 1", b"self.reset()"), (b"Ok(())", b"unsafe { Ok(()) }"),
                (b"#[cfg(test)]", b"#[cfg(any())]"), (b"mod tests {", b"mod tests { {")):
            with self.subTest(old=old, new=new), self.assertRaises(r0.SourceError):
                extract(CODE.replace(old, new))
        for suffix in (b"pub fn more() {}", b"// test", b"\xff", b"}"):
            with self.assertRaises(r0.SourceError) as caught:
                extract(CODE + suffix)
            self.assertEqual(caught.exception.offset, len(CODE))

    def test_bound_and_ordered_command_limit(self):
        extra = b"self.len += 1;" * adapter.MAX_COMMANDS
        for code in (CODE + b" " * r0.MAX_SOURCE, CODE.replace(b"Ok(())", extra + b"Ok(())")):
            with self.assertRaises(r0.SourceError) as caught:
                extract(code)
            self.assertEqual(caught.exception.kind, "INCONCLUSIVE")

    def test_stale_model_and_projection_are_rederived(self):
        subject = fixture.subject(INPUTS, FILES)
        projection = adapter.prepare(CODE, subject)[3]
        from tools import buffer_source_map
        reads = buffer_source_map.prepare(CODE, projection["projection"])[3]
        rows = {"buffer.model": dict(subject=subject), "buffer.correspondence": projection,
                buffer_source_map.PHASE: reads}
        for key in reads:
            with self.assertRaises(ValueError):
                adapter.validate(rows | {buffer_source_map.PHASE: reads | {key: None}})
        adapter.validate(rows)
        for key in projection:
            with self.assertRaises(ValueError):
                adapter.validate(rows | {"buffer.correspondence": projection | {key: None}})
        for key in rows:
            with self.assertRaises(ValueError):
                adapter.validate({k: v for k, v in rows.items() if k != key})
        with patch.object(fixture, "fixture_inputs", return_value=INPUTS | {"tools/fixed_buffer.py": b"changed"}):
            with self.assertRaises(ValueError):
                adapter.validate(rows)
        with patch.object(fixture, "fixture_sources", return_value=FILES | {"fixed.rs": CODE + b"\n"}):
            with self.assertRaises(ValueError):
                adapter.validate(rows)
