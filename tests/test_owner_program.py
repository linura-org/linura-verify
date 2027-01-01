"""B1 source correspondence, lexical ownership, decision and context controls."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import fixed_buffer, native, owned_buffer, owner_program, r0  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class Projection(unittest.TestCase):
    def setUp(self):
        fixture = owned_buffer.FIXTURE
        files = fixed_buffer.fixture_sources(fixture, ())
        self.source = files["owned.rs"]
        self.subject = fixed_buffer.subject(fixed_buffer.fixture_inputs(fixture, native.ROOT), files)
        self.model = fixture.phases()[0]

    def test_exact_effect_inventory(self):
        codes, packet, expected, scope = owner_program.prepare(self.source, self.subject)
        self.assertEqual(len(set(codes)), 12)
        self.assertEqual(expected, canonical([True] * 3 + [False] * 9))
        baseline = dict(initial=0, guard="full", store="length", advance=1, decrement=1,
                        takeLast=True, shrink=True, stop="length", destroy=True)
        changed = [dict(guard="atLeast"), {}, dict(initial=1), dict(guard="different"),
                   dict(store={"literal": {"n": 0}}), dict(advance=2), dict(decrement=2),
                   dict(takeLast=False), dict(shrink=False), dict(stop="capacity"), dict(destroy=False)]
        self.assertEqual(packet, canonical([baseline, *(baseline | diff for diff in changed)]))
        self.assertEqual((scope["accepted"], scope["refused"]), (3, 9))

    def test_reject_unbound_shadowed_or_unmodeled_operations(self):
        for old, new in ((b"let value =", b"let last ="), (b"return Err(value)", b"return Err(other)"),
                         (b"Some(value);", b"Some(other);"), (b".take()", b".clone()"),
                         (b"|x| x.", b"|z| x."), (b"drop(value);", b"drop(other);"),
                         (b"self.len += 1;", b"self.len += 1; self.len += 1;"),
                         (b"checked_sub(1)", b"checked_sub(256)"),
                         (b"impl<T,", b"#[cfg(any())] impl<T,"),
                         (b"slots: [Option<T>", b"pub slots: [Option<T>"),
                         (b"let last", b"let std")):
            source = self.source.replace(old, new)
            self.assertNotEqual(source, self.source)
            with self.subTest(edit=new), self.assertRaises(r0.SourceError):
                owner_program.Parser(source).extract()

    def test_inactive_module_must_end_at_end_of_file(self):
        bare = self.source.partition(b"#[cfg(test)]")[0]
        self.assertEqual(owner_program.Parser(bare).extract(), owner_program.Parser(self.source).extract())
        for data in (self.source.rstrip()[:-1], self.source + b"fn extra() {}",
                     self.source + b" " * r0.MAX_SOURCE, bare + b'#[cfg(test)] mod tests { "}" } fn f() {}'):
            with self.assertRaises(r0.SourceError):
                owner_program.Parser(data).extract()

    def test_measurement_requires_complete_same_subject(self):
        details = owner_program.prepare(self.source, self.subject)[3]
        observed = {self.model: dict(subject=self.subject), owner_program.PHASE: details}
        owner_program.validate(observed)
        for key, value in ((self.model, dict(subject="stale")), (owner_program.PHASE, None),
                           (owner_program.PHASE, dict(details, accepted=True)),
                           (owner_program.PHASE, dict(details, projection="stale"))):
            with self.assertRaisesRegex(ValueError, "stale owner"):
                owner_program.validate(observed | {key: value})


if __name__ == "__main__":
    unittest.main()
