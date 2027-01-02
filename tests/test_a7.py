"""Loop diagnostics are independent of Lean certification and public replay."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a7, native  # noqa: E402


def always(_):
    return True


def identity(i):
    return i


class Obligations(unittest.TestCase):
    def test_examples(self):
        a7.controls()
        source = (Path(__file__).resolve().parents[1] / "profiles/a7/lib.rs").read_bytes()
        shape = a7.source_shape(source)
        self.assertEqual(shape["format"], "linura-verify.a7-loop-shape/v1")
        self.assertEqual(shape["bodies"], ("drain", "fill"))

    def test_source_shape_rejects_redirected_loops_and_updates(self):
        source = (Path(__file__).resolve().parents[1] / "profiles/a7/lib.rs").read_bytes()
        for changed in (source.replace(b"while x > 0", b"if x > 0"),
                        source.replace(b"x += 1", b"x = x")):
            with self.assertRaisesRegex(ValueError, "A7 loop"):
                a7.source_shape(changed)

    def test_complete_token_stream_and_all_controls(self):
        source = a7.fixture(native.ROOT)[a7.RUST[0]]
        shape, programs, packet = a7.projections(source)
        self.assertEqual(len(programs), 4)
        self.assertIn(b'"aboveZero":false', packet)
        for key in ("aboveZero", "useStride", "plusOne"):
            fields, _ = a7.project(programs[key])
            self.assertEqual([k for k, v in fields.items() if not v], [key])
            with self.assertRaisesRegex(ValueError, "A7 loop"):
                a7.source_shape(programs[key])
        alternate = source.replace(b"x += 1;", b"/* x += 2; */ x  +=   1;")
        self.assertEqual(a7.source_shape(alternate), shape)
        for old, new in ((b"while x > 0", b"while false {} while x > 0"),
                         (b"assert!(stride > 0);", b""),
                         (b"while limit > x", b"while x > limit"),
                         (b"x = if", b"x = x; if"),
                         (b"x += 1;", b"/* x += 1 */ x = x + 1;"),
                         (b"x += 1;", b"x += 10;"),
                         (b"x += 1;", b"x += 1; continue;"),
                         (b"x += 1;", b"x += 1; break;"),
                         (b"x += 1;", b"x += 1; return x;"),
                         (b"x > stride", b"x > 1"),
                         (b"x - stride", b"stride - x"),
                         (b"pub fn fill", b"fn unused() {} pub fn fill")):
            self.assertEqual(source.count(old), 1)
            with self.subTest(edit=new), self.assertRaisesRegex(ValueError, "A7 loop"):
                a7.source_shape(source.replace(old, new))
        for bad in (b"", b"x" * 65537, source + b"\xff", source + b"/*"):
            with self.assertRaises(ValueError):
                a7.source_shape(bad)

    def test_source_and_driver_checked_before_any_build(self):
        files = a7.fixture(native.ROOT)
        for path, old, new in ((a7.RUST[0], b"x - stride", b"x - 1"),
                               (a7.RUST[1], b"(true, 13)", b"(true, 7)")):
            self.assertEqual(files[path].count(old), 1)
            bad = files | {path: files[path].replace(old, new)}
            with patch.object(a7, "fixture", return_value=bad), self.assertRaises(ValueError):
                a7.exercise(None, None, None, None, None, "a"*64)

    def test_replay_recomputes_source_even_for_matching_rows(self):
        rows = ("a7.proofs", "a7.rust")
        expected = a7.prepare("a"*64)[-1]
        a7.validate(dict.fromkeys(rows, expected))
        for field in expected:
            with self.subTest(field=field), self.assertRaises(ValueError):
                a7.validate(dict.fromkeys(rows, expected | {field: None}))
        files = a7.fixture(native.ROOT)
        changed = files | {a7.RUST[0]: files[a7.RUST[0]] + b"\n"}
        with patch.object(a7, "fixture", side_effect=lambda _: changed.copy()), self.assertRaises(ValueError):
            a7.validate(dict.fromkeys(rows, expected))

    def test_unrelated_stride_and_exit(self):
        def run(step):
            return a7.violation(always, always, lambda x: x < 3, identity, step)
        self.assertIsNone(run(lambda x: x - 3 if x >= 3 else None))
        self.assertEqual(run(lambda x: x - 3 if x > 3 else None), ("exit", 3))

    def test_expanding_rank_is_not_a_termination_argument(self):
        self.assertEqual(a7.violation(always, always, always, lambda i: 255 - i,
                                      lambda i: i - 1 if i else None), ("descent", 1))

    def test_excludes_faults_under_the_invariant(self):
        def underflow(i):
            return i - 1
        self.assertEqual(a7.violation(always, always, always, identity, underflow), ("fault", 0))
        self.assertEqual(a7.violation(always, always, always, identity,
                                      lambda _: 1 // 0), ("fault", 0))
        self.assertEqual(a7.violation(always, always, always, identity,
                                      lambda _: False), ("fault", 0))

    def test_exit_must_cover_the_whole_invariant(self):
        self.assertEqual(a7.violation(lambda x: x == 0, always, lambda x: x == 0,
                                      identity, lambda _: None), ("exit", 1))

    def test_unreachable_states_outside_invariant(self):
        valid = lambda x: x < 2
        self.assertIsNone(a7.violation(valid, valid, always, identity,
                                       lambda x: None if valid(x) else 300))

    def test_redirected_or_extra_source_rejected_before_compilation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            work = root / "profiles/a7"
            work.mkdir(parents=True)
            for name in ("lib.rs", "corpus.rs"):
                (work / name).write_bytes(b"fixture")
            self.assertEqual(set(a7.fixture(root)), set(a7.RUST))
            (work / "extra.rs").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "inventory"):
                a7.fixture(root)
            (work / "extra.rs").unlink()
            (work / "lib.rs").rename(root / "other.rs")
            (work / "lib.rs").symlink_to(root / "other.rs")
            with self.assertRaisesRegex(ValueError, "module path"):
                a7.fixture(root)
            work.rename(root / "actual")
            work.symlink_to(root / "actual")
            with self.assertRaisesRegex(ValueError, "module directory"):
                a7.fixture(root)

    def test_no_extension_of_public_replay(self):
        self.assertFalse(any("a7" in p.lower() for p in native.CONSUMER_INPUTS))


if __name__ == "__main__":
    unittest.main()
