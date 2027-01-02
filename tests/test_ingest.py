"""Checked partial ingestion, prefix publication and exact retry slices."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffered_scanner, field_sequence, ingest, linked_scanner, native, r0  # noqa: E402

SOURCE = (native.ROOT / "profiles/ingest/feed.rs").read_bytes()


class Bindings(unittest.TestCase):
    def test_independent_lifetimes_and_cursor_references(self):
        parser = ingest.Parser(SOURCE)
        program = parser.extract()
        self.assertEqual(program, dict(backwards=False, start=0, value="incoming", breakOnErr=True,
                                       step=1, depth=None, suffix=True))
        self.assertEqual(set(parser.names), {"store", "batch", "receiver", "source",
                                             "cursor", "element", "limit", "capacity"})
        for role, spans in parser.sites.items():
            self.assertEqual(len(spans), 2 if role in {"element", "limit", "capacity"} else 3)
            for start, stop in spans:
                self.assertEqual(SOURCE[start:stop], parser.names[role].encode())
        renamed = SOURCE
        for index, name in enumerate(parser.names.values()):
            new = b"CAPACITY" if name == "N" else f"local{index}".encode()
            renamed = renamed.replace(name.encode(), new)
        self.assertEqual(ingest.Parser(renamed).extract(), program)

    def test_no_hidden_or_unresolved_effects(self):
        for before, after in (
            (b"Buffer<N>", b"Buffer<4>"), (b"Buffer<N>", b"Buffer<M>"),
            (b"&'store mut", b"&'batch mut"), (b"&'store mut", b"&'store"),
            (b"Report<'store>", b"Report<'batch>"), (b"'batch", b"'store"),
            (b"input: &'batch", b"input: &' batch"), (b"'batch [u8])", b"'store [u8])"),
            (b"let mut used", b"let mut depth"), (b"&byte in", b"&used in"),
            (b"buffer.push", b"other.push"), (b"push(byte)", b"push(depth)"),
            (b"break;", b"continue;"), (b"used += 1;", b"used += 1; used += 1;"),
            (b"as_slice()", b"as_slice()[1..]"), (b"buffer.as_slice()", b"input"),
            (b"&input[used..]", b"&buffer.as_slice()[used..]"),
            (b"sequence::parse", b"crate::other::parse"),
            (b"in input {", b"in input.iter().skip(1) {"),
        ):
            with self.subTest(after=after):
                self.assertIn(before, SOURCE)
                with self.assertRaises(r0.SourceError):
                    ingest.Parser(SOURCE.replace(before, after)).extract()

    def test_bounded_and_closed(self):
        for data in (SOURCE + b"pub fn ignored() {}", SOURCE + b"\x00", SOURCE[:-3], b"\xff"):
            with self.assertRaises(r0.SourceError):
                ingest.Parser(data).extract()
        with self.assertRaises(r0.SourceError) as raised:
            ingest.Parser(SOURCE + b" " * r0.MAX_SOURCE)
        self.assertEqual(raised.exception.kind, "INCONCLUSIVE")

    def test_one_control_per_effect(self):
        variants = ingest.variants(SOURCE)
        programs, _ = ingest.project(variants)
        self.assertEqual(programs[:4], [programs[0]] * 4)
        for key, program in zip(tuple(variants)[4:], programs[4:], strict=True):
            self.assertEqual([k for k in program if program[k] != programs[0][k]], [key])
        with self.assertRaises(ValueError):
            ingest.project(variants | {"value": variants["depth"]})
        del variants["suffix"]
        with self.assertRaises(ValueError):
            ingest.project(variants)


    def test_return_binding_resolution(self):
        locals_form = ingest.variants(SOURCE)["locals"]
        parser = ingest.Parser(locals_form)
        self.assertEqual(parser.extract(), ingest.Parser(SOURCE).extract())
        self.assertEqual(set(parser.names.values()) & {"pending", "seen"}, {"pending", "seen"})
        for bad in (locals_form.replace(b"(seen, pending)", b"(pending, seen)"),
                    locals_form.replace(b"seen", b"depth"),
                    locals_form.replace(b"(seen, pending)", b"(seen, input)"),
                    locals_form.replace(b"let seen =", b"let x = &input[used..]; let seen ="),
                    locals_form.replace(b"let seen =", b"buffer.push(1); let seen ="),
                    locals_form[:locals_form.index(b"let seen") + 4]):
            with self.assertRaises(r0.SourceError):
                ingest.Parser(bad).extract()


class Reports(unittest.TestCase):
    def test_same_published_answer_does_not_determine_retry_bytes(self):
        data = (b"\x00\x00\x01\x00a", b"\x00\x00\x01\x00b")
        self.assertEqual(*(buffered_scanner.observe(4, 1, raw, "published") for raw in data))
        remaining = []
        for raw in data:
            offered = raw[2:]
            row = ingest.observe(4, 1, raw[:2], offered, "feed")
            offset = int.from_bytes(row[:4], "little")
            count = int.from_bytes(row[4:8], "little")
            self.assertEqual((offset, count), (2, 1))
            self.assertEqual(row[8:-6], field_sequence.observe(1, raw[:4]))
            remaining.append(offered[offset:offset+count])
        self.assertEqual(remaining, [b"a", b"b"])

    def test_full_zero_and_empty_suffix_origins(self):
        for cap, prior, offered, start in ((0, b"", b"ab", 0), (1, b"\x00", b"ab", 0),
                                           (2, b"", b"\x00\x00", 2), (2, b"a", b"", 0)):
            row = ingest.observe(cap, 0, prior, offered, "feed")
            self.assertEqual(row[:8], start.to_bytes(4, "little") + (len(offered) - start).to_bytes(4, "little"))
            self.assertTrue(row.endswith(prior + offered[:start]))
        with self.assertRaises(ValueError):
            ingest.observe(1, 0, b"ab", b"", "feed")
        with self.assertRaises(ValueError):
            ingest.observe(1, 0, b"", b"", "start")

    def test_nested_error_precedence_and_exact_budget(self):
        data = b"\x04\x00\x02\x00\xfe\xff\x01"
        row = ingest.observe(8, 2, data[:3], data[3:], "feed")
        report = row[8:-9]
        self.assertEqual(report[-6:], bytes((1, 0, 4, 0, 0, 0)))
        self.assertEqual(report[0:2] + report[8:10], bytes((3, 2, 3, 1)))
        self.assertEqual(row[-9], 2)
        self.assertNotEqual(row, ingest.observe(8, 2, data[:3], data[3:], "depth"))

    def test_reconstruct_across_partial_delivery(self):
        for cap, depth, prior, offered in ingest.cases():
            used = min(cap - len(prior), len(offered))
            row = ingest.observe(cap, depth, prior, offered, "feed")
            self.assertEqual(int.from_bytes(row[:4], "little"), used)
            self.assertEqual(int.from_bytes(row[4:8], "little"), len(offered) - used)
            length = len(prior) + used
            self.assertEqual(row[-length-1:] + offered[used:], bytes([length]) + prior + offered)


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files, _, subject = field_sequence.subject_inputs(native.ROOT)
        packet, decisions, _, _, links = linked_scanner.prepare(files, subject)
        cls.request, cls.matrix, cls.proofs, _, _, _, cls.answers, cls.loans, cls.scope = ingest.prepare(
            files, packet, decisions, links)

    def test_loan_checks_cannot_disappear_during_regeneration(self):
        parts = ingest.LOANS.copy()
        variants = [{}, dict(reversed(list(parts.items()))), parts | {"extra": "fn extra() {}"}]
        for name in parts:
            variants.append({key: code for key, code in parts.items() if key != name})
            variants.append(parts | {name: ""})
        variants.append(parts | {"E0499": parts["E0505"]})
        for i, controls in enumerate(variants):
            with self.subTest(case=i), patch.object(ingest, "LOANS", controls):
                with self.assertRaisesRegex(ValueError, "loan controls"):
                    ingest.current()

    def test_captured_compiler_inputs_cover_both_legal_orders(self):
        self.assertEqual(list(self.loans), ["valid", "E0499", "E0505"])
        self.assertEqual(self.scope["loan_controls"], list(self.loans))
        with patch.dict(ingest.LOANS, {}, clear=True):
            self.assertIn("drop(report);", self.loans["valid"])
            self.assertIn("drop(input);", self.loans["valid"])
            self.assertEqual(self.loans["valid"].count("feed::feed("), 2)
            self.assertNotEqual(self.loans["E0499"], self.loans["E0505"])

    def test_cross_product(self):
        self.assertEqual(json.loads(self.matrix), [
            [[[(i < 4 and j < 3 and k < 3 and m < 3) for m in range(15)]
              for k in range(12)] for j in range(15)] for i in range(11)
        ])
        self.assertEqual(set(self.proofs), {name + ".lean" for name in ingest.MODULES})
        self.assertEqual(self.scope["programs"], 29700)
        self.assertEqual(self.scope["matched"], 108)
        self.assertEqual((self.scope["bindings"], self.scope["references"]), (8, 13))
        self.assertEqual(len(set(self.answers.values())), 7)
        self.assertEqual(self.scope["changed"], dict(backwards=2667, value=4767, depth=10487,
                                                       breakOnErr=13958, step=5432, suffix=13958))
        self.assertEqual(self.scope["counts"], dict(cases=16457, prior=12948, partial=1949, refusal=10475,
                                                      attempts=22987, peak=2, with_frames=1174))

    def test_missing_or_changed_dependency_fails_before_verdict(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name, raw in self.proofs.items():
                (work / name).write_bytes(raw)
            ingest.check_proofs(work, self.proofs)
            with self.assertRaisesRegex(ValueError, "closure"):
                ingest.check_proofs(work, {k: v for k, v in self.proofs.items() if k != "BufferKernel.lean"})
            (work / "LinkedKernel.lean").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "changed"):
                ingest.check_proofs(work, self.proofs)
            with self.assertRaisesRegex(ValueError, "changed"):
                ingest.check_proofs(work / "absent", self.proofs)

    def test_reject_detached_programs_before_execution(self):
        files, _, subject = field_sequence.subject_inputs(native.ROOT)
        packet, decisions, _, _, links = linked_scanner.prepare(files, subject)
        for args in ((files | {"field.rs": b""}, packet, decisions, links),
                     (files, packet, decisions.replace(b"false", b"true", 1), links),
                     (files, packet + b" ", decisions, links),
                     (files, packet, decisions, links | {"subject": "0" * 64})):
            with self.assertRaisesRegex(ValueError, "detached"):
                ingest.check_link(*args)
        with patch.object(ingest, "cases", return_value=[]), self.assertRaisesRegex(ValueError, "coverage"):
            ingest.corpus()

    def test_stale_scope_and_detached_components(self):
        rows = {ingest.PHASE: self.scope, linked_scanner.PHASE: {"subject": self.scope["links"]},
                "buffer.correspondence": {"projection": self.scope["buffer"]}}
        ingest.validate(rows)
        with patch.object(ingest, "current", return_value=self.scope):
            for name in rows:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    ingest.validate(rows | {name: {}})
            for key, value in (("subject", "0" * 64), ("matched", 109), ("bindings", 7),
                               ("counts", {}), ("changed", {}), ("loan_controls", ["valid"])):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    ingest.validate(rows | {ingest.PHASE: self.scope | {key: value}})


if __name__ == "__main__":
    unittest.main()
