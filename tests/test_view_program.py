"""A9 projection controls include the A11 caller and the independent compiler checks."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, r0, shared_views, span_reborrow, view_program as view  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class Projection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inputs = span_reborrow.sources(native.ROOT)
        cls.source = inputs["views.rs"]
        cls.flat = shared_views.measurement(native.ROOT)
        cls.nested = span_reborrow.measurement(inputs, *span_reborrow.corpus())
        cls.codes, cls.packet, cls.expected, cls.details = view.prepare(inputs, cls.nested, cls.flat)

    def test_exact_effect_inventory(self):
        baseline = dict(lhs="start", rhs="count", beginAt="start", childStart="start", childCount="count",
                        indexedRead=True, consume=True, indexedWrite=True, useValue=True,
                        onSuccess=True, onFailure=False)
        mutations = [{}, dict(lhs="count", rhs="start"), {}, dict(rhs="start"), dict(lhs="count"),
                     dict(beginAt="zero"), dict(childStart="zero"), dict(childCount="start"),
                     dict(indexedRead=False), dict(indexedWrite=False), dict(useValue=False),
                     dict(onSuccess=False), dict(onFailure=True), dict(consume=False),
                     dict(indexedRead=False, indexedWrite=False)]
        self.assertEqual(len(set(self.codes)), 15)
        self.assertEqual(self.packet, canonical([baseline | m for m in mutations]))
        self.assertEqual(self.expected, canonical([True] * 3 + [False] * 12))
        self.assertEqual(self.codes[13], self.source.replace(b"release(self)", b"release(&self)"))

    def test_names_resolve_in_the_method_where_they_are_bound(self):
        source = self.source.replace(b"start", b"from").replace(b"count", b"width")
        self.assertNotEqual(source, self.source)
        self.assertEqual(view.Parser(source).extract(), view.Parser(self.source).extract())
        for original, changed in ((b"let end", b"let start"), (b".checked_add(count)", b".checked_add(index)"),
                                  (b"owner.get", b"input.get"), (b"Some(slot)", b"Some(value)"),
                                  (b"*slot = value", b"*slot = foreign"), (b"index: usize,", b"value: usize,"),
                                  (b"self.0, start, count", b"self.0, end, count")):
            candidate = self.source.replace(original, changed)
            self.assertNotEqual(candidate, self.source)
            with self.subTest(edit=changed), self.assertRaises(r0.SourceError):
                view.Parser(candidate).extract()

    def test_fail_closed_on_different_library_or_ownership_semantics(self):
        for original, changed in ((b"checked_add", b"wrapping_add"), (b"count)?;", b"count).unwrap();"),
                                  (b"start..end", b"start..=end"), (b"index: usize", b"index: u8"),
                                  (b"Loan<'_>", b"Loan<'static>"), (b"self.0.get", b"self.0.get_unchecked"),
                                  (b"release(self) {}", b"release(self) { drop(self); }"),
                                  (b"pub fn read", b"#[cfg(any())] pub fn read")):
            candidate = self.source.replace(original, changed)
            self.assertNotEqual(candidate, self.source)
            with self.subTest(edit=changed), self.assertRaises(r0.SourceError):
                view.Parser(candidate).extract()
        for candidate in (self.source + b"fn after() {}", self.source * 2, b" " * (r0.MAX_SOURCE + 1)):
            with self.assertRaises(r0.SourceError):
                view.Parser(candidate).extract()

    def test_unrelated_or_incomplete_histories_cannot_bind(self):
        flat = dict.fromkeys(("borrow.model", "borrow.rust", "borrow.controls"), self.flat)
        nested = dict.fromkeys(span_reborrow.PHASES, self.nested)
        observed = flat | nested | {view.PHASE: self.details}
        view.validate(observed)
        self.assertEqual((self.details["accepted"], self.details["refused"]), (3, 12))
        for key in observed:
            with self.subTest(key=key), self.assertRaises(ValueError):
                view.validate(observed | {key: None})
        for key, data in (("borrow.model", dict(self.flat, subject="1" * 64)),
                          ("reborrow.rust", dict(self.nested, trials=True)),
                          (view.PHASE, dict(self.details, refused=10)),
                          (view.PHASE, dict(self.details, refused=11))):
            self.assertIn(key, observed)
            with self.subTest(key=key), self.assertRaises(ValueError):
                view.validate(observed | {key: data})


if __name__ == "__main__":
    unittest.main()
