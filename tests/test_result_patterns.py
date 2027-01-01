"""Pattern coverage, payload resolution, lexical limits and transcript binding."""

from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence, native, r0, result_patterns as patterns  # noqa: E402

FILES, _, SUBJECT = field_sequence.subject_inputs(native.ROOT)
SOURCE = FILES["repeated.rs"]


class ResultPatterns(unittest.TestCase):
    def test_match_order_renaming_and_field_order(self):
        programs = {key: patterns.extract(code) for key, code in patterns.trials(SOURCE)}
        original = programs["original"]
        self.assertEqual(original, [
            dict(kind=i, output=dict(tag=tag, level=None if i else 0, cursor=None))
            for i, tag in enumerate((4, 0, 1, 2))
        ])
        self.assertEqual(programs["aliases"], original)
        self.assertEqual(programs["order"], original[1:] + original[:1])
        self.assertEqual([arm["kind"] for arm in programs["swap"]], [0, 3, 2, 1])
        for name, pos, member in (("success", 0, "cursor"), ("level", 2, "level"), ("position", 3, "cursor")):
            expected = patterns.extract(SOURCE)
            expected[pos]["output"][member] = 0
            self.assertEqual(programs[name], expected)
        renamed = SOURCE.replace(b"terminal(end:", b"terminal(answer:").replace(b"match end", b"match answer")
        self.assertEqual(patterns.extract(renamed), original)

    def test_byte_spans_include_the_resolved_bindings(self):
        for label, code in patterns.trials(SOURCE):
            program, sites = patterns.project(code)
            self.assertEqual(len(sites), 4)
            last = 0
            for arm, site in zip(program, sites, strict=True):
                self.assertEqual(arm["kind"], site["kind"])
                start, output, end = (site[k] for k in ("start", "output", "end"))
                self.assertLessEqual(last, start)
                self.assertTrue(code[start:output].startswith(b"Err(" if arm["kind"] else b"Ok("))
                self.assertTrue(code[output:end].startswith(b"("))
                self.assertTrue(code[output:end].endswith(b"),"))
                last = end
            if label == "aliases":
                self.assertEqual((sites[-1]["level"], sites[-1]["cursor"]), ("level", "at"))

    def test_unsupported_patterns_and_bindings(self):
        for old, new in (
                (b"Ok(pos) => (4, 0, pos),", b""),
                (b"Ok(pos)", b"_"), (b"Ok(pos)", b"Ok(_)"),
                (b"Ok(pos)", b"Ok(pos) if pos > 0"), (b"Ok(pos)", b"Ok(pos) | Ok(pos)"),
                (b"Ok(pos)", b"Ok(end)"), (b"Ok(pos)", b"Ok(unsafe)"),
                (b"ShortHeader", b"ShortPayload"), (b"ShortHeader", b"Unrecognized"),
                (b"pos) =>", b"pos) = >"), (b"match end", b"match other"),
                (b"depth,", b"depth: offset,"), (b"depth,", b"offset,"),
                (b"depth,", b"..,"), (b"depth,", b""),
                (b"offset,", b"offset: pos,"), (b"offset,", b"offset: end,"),
                (b"4, 0, pos", b"256, 0, pos"), (b"4, 0, pos", b"4, depth, pos"),
                (b"4, 0, pos", b"4, 0, pos + 1"), (b"4, 0, pos", b"4, 0, offset"),
                (b"0, depth, offset", b"0, offset, depth"), (b"depth,", b"depth: mut depth,"),
                (b"fn main()", b"enum Result {}\nfn main()")):
            with self.subTest(new=new), self.assertRaises(r0.SourceError):
                patterns.extract(SOURCE.replace(old, new, 1))

    def test_full_caller_and_source_boundary(self):
        with self.assertRaisesRegex(ValueError, "unreviewed result caller"):
            patterns.extract(SOURCE.replace(b"terminal(report.end)", b"terminal(Ok(0))"))
        size = r0.MAX_SOURCE - len(SOURCE)
        self.assertEqual(patterns.extract(b" " * size + SOURCE), patterns.extract(SOURCE))
        with self.assertRaises(r0.SourceError) as failure:
            patterns.extract(b" " * (size + 1) + SOURCE)
        self.assertEqual((failure.exception.offset, failure.exception.kind), (r0.MAX_SOURCE, "INCONCLUSIVE"))
        bad = SOURCE.replace(b"Ok(pos)", b"Ok(@pos)")
        with self.assertRaises(r0.SourceError) as failure:
            patterns.extract(bad)
        self.assertEqual(failure.exception.offset, bad.index(b"@"))

    def test_all_selections_and_distinct_rust_failures(self):
        variants, packet, expected, rust, details = patterns.prepare(FILES, SUBJECT)
        rows, checks = json.loads(packet), json.loads(expected)
        self.assertEqual(len(rows), len(checks))
        self.assertEqual(len(rows), 270)
        self.assertEqual(checks[:7], [True] * 3 + [False] * 4)
        self.assertEqual(checks[7:263], [sorted(t) == list(range(4)) for t in product(range(4), repeat=4)])
        self.assertFalse(any(checks[263:]))
        self.assertEqual(details["mismatches"], {"swap": 14492, "success": 310, "level": 996, "position": 1019})
        self.assertEqual(set(variants), set(rust))
        self.assertEqual(len(set(rust.values())), 5)
        self.assertEqual(rust["original"], field_sequence.corpus()[1])

    def test_exact_corpus_and_subject_required(self):
        details = patterns.prepare(FILES, SUBJECT)[-1]
        rows = {name: dict(subject=SUBJECT, expected=details["expected"], corpus=details["corpus"]) for name in field_sequence.PHASES}
        rows[patterns.PHASE] = details
        patterns.validate(rows)
        for name, row in rows.items():
            with self.assertRaises(ValueError):
                patterns.validate({k: v for k, v in rows.items() if k != name})
            for key in row:
                with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                    patterns.validate(rows | {name: row | {key: None}})


if __name__ == "__main__":
    unittest.main()
