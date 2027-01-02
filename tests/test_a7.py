"""Loop diagnostics are independent of Lean certification and public replay."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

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
