"""Check interruption boundaries, exactly-once observations and withheld claims."""

from collections import Counter
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import fixed_buffer, native, partial_buffer as cleanup  # noqa: E402


class PartialBuffer(unittest.TestCase):
    def test_constructed_local_and_full_rejection_both_precede_slots(self):
        before = cleanup.Cut(4, 4, 2, False, cleanup.UNWIND)
        staged = replace(before, stage=True)
        full = replace(before, capacity=2, attempts=4)
        self.assertEqual(before.observe(), bytes([1, 0, 2, 2, 1, 2, 1, 2, 2, 1, 0]))
        self.assertEqual(staged.observe(), bytes([2, 3, 1, 2, 1, 2, 1, 3, 3, 2, 1, 0]))
        self.assertEqual(full.observe(), bytes([3, 3, 1, 2, 1, 2, 1, 3, 3, 2, 1, 0]))
        self.assertEqual(replace(full, capacity=0).observe(), bytes([3, 1, 3, 0, 1, 1, 1, 0]))
        self.assertEqual(replace(before, attempts=8).observe(),
                         bytes([0, 0, 0, 4, 1, 2, 3, 4, 1, 4, 4, 3, 2, 1, 0]))

    def test_abort_and_unknown_never_claim_cleanup(self):
        for size in (0, 3):
            cut = cleanup.Cut(4, size, size, True, cleanup.NORMAL)
            answer = cut.observe()
            abort = replace(cut, exit=cleanup.ABORT)
            self.assertEqual(abort.inspect(abort.observe()), "abort")
            self.assertEqual(abort.observe()[4+size:], bytes([2, 0, size, *range(size, 0, -1)]))
            for tag in (3, 97, 255):
                unknown = replace(cut, exit=tag)
                self.assertEqual(unknown.inspect(unknown.observe()), "unknown")
                self.assertEqual(unknown.observe()[4+size:], b"\xff")
                for client in (abort, unknown, replace(cut, exit=cleanup.UNWIND)):
                    with self.assertRaises(ValueError):
                        client.inspect(answer)

    def test_every_prefix_exit_and_mutated_observation(self):
        cuts = list(cleanup.cases())
        data, good, skipped, repeated, counts = cleanup.corpus()
        self.assertEqual(len(set(cuts)), 1280)
        self.assertEqual(data, b"".join(c.request() for c in cuts))
        self.assertEqual(len(data), 5 * len(cuts))
        for copies, records in enumerate((skipped, good, repeated)):
            self.assertEqual(records, b"".join(c.observe(copies=copies) for c in cuts))

        faults = Counter()
        for cut in cuts:
            row = cut.observe()
            stop, local, untouched, slots = row[:4]
            stored = list(row[4:4+slots])
            owners = stored + ([local] if local else [])
            self.assertEqual(owners + list(range(len(owners)+1, cut.planned+1)), list(range(1, cut.planned+1)))
            self.assertEqual(len(owners) + untouched, cut.planned)
            self.assertLessEqual(slots, cut.capacity)
            self.assertEqual(bool(local), stop in (2, 3))
            if stop == 3:
                self.assertEqual(slots, cut.capacity)
                self.assertGreater(cut.attempts, slots)
            if cut.exit == cleanup.UNKNOWN:
                continue
            tag, n = row[4+slots:6+slots]
            log, debt = row[6+slots:6+slots+n], row[6+slots+n:]
            self.assertEqual(tag, cut.exit)
            self.assertEqual(debt[0], len(debt)-1)
            self.assertEqual(list(log + debt[1:]), owners[::-1])
            if tag == cleanup.ABORT:
                self.assertEqual(log, b"")
                continue
            self.assertEqual(debt, b"\x00")
            self.assertEqual(cut.inspect(row), "cleaned")
            if owners:
                faults[tag] += 1
                for copies in (0, 2):
                    wrong = cut.observe(copies=copies)
                    self.assertEqual(wrong[:5+slots], row[:5+slots])
                    with self.assertRaises(ValueError):
                        cut.inspect(wrong)
        self.assertEqual(faults, {0: 280, 1: 280})
        self.assertEqual(counts["partial"], 632)

    def test_reject_reorder_or_equal_count_substitution(self):
        cut = cleanup.Cut(5, 4, 2, True, cleanup.NORMAL)
        row = cut.observe()
        for suffix in (b"\x03\x01\x02\0", b"\x03\x02\x02\0", b"\x04\x02\x01\0", b"", row[-4:] + b"x"):
            with self.assertRaises(ValueError):
                cut.inspect(row[:-4] + suffix)
        for changed in (dict(stage=1), dict(capacity=-1), dict(exit=False), dict(planned=256)):
            with self.assertRaises(ValueError):
                replace(cut, **changed).request()

    def test_mutations_require_exact_sources_and_corpus(self):
        files = fixed_buffer.fixture_sources(cleanup.FIXTURE, cleanup.IMPORTS)
        self.assertEqual(files["owned.rs"], (native.ROOT / "profiles/ownership/owned.rs").read_bytes())
        source = files["guard.rs"]
        self.assertEqual(len({source, *cleanup.controls(source)}), 3)
        for bad in (b"", source * 2):
            with self.assertRaises(ValueError):
                list(cleanup.controls(bad))
        with patch.object(cleanup, "cases", return_value=[]), self.assertRaises(ValueError):
            cleanup.corpus()
        with self.assertRaises(ValueError):
            fixed_buffer.fixture_sources(cleanup.FIXTURE, cleanup.IMPORTS * 2)

    def test_imported_inventory_fails_closed(self):
        with TemporaryDirectory() as tmp, patch.object(native, "ROOT", Path(tmp)):
            for profile, inventory in (("cleanup", cleanup.RUST), cleanup.IMPORTS[0][:2]):
                folder = Path(tmp) / "profiles" / profile
                folder.mkdir(parents=True)
                for name in inventory:
                    (folder / name).write_bytes(b"// source")
            def read():
                return fixed_buffer.fixture_sources(cleanup.FIXTURE, cleanup.IMPORTS)
            self.assertEqual(set(read()), {"owned.rs", *cleanup.RUST})
            (folder / "extra.rs").touch()
            with self.assertRaises(ValueError):
                read()
            (folder / "extra.rs").unlink()
            (folder / "owned.rs").unlink()
            (folder / "owned.rs").symlink_to(folder / "corpus.rs")
            with self.assertRaises(ValueError):
                read()

    def test_distinct_phase_scope_and_private_checker(self):
        scope = dict(subject="b" * 64, corpus="c" * 64, expected="d" * 64, **cleanup.COUNTS)
        observed = {name: scope for name in ("cleanup.model", "cleanup.rust", "cleanup.controls")}
        cleanup.validate(observed)
        for name in observed:
            with self.assertRaises(ValueError):
                cleanup.validate({k: v for k, v in observed.items() if k != name})
            for key in scope:
                with self.assertRaises(ValueError):
                    cleanup.validate(observed | {name: scope | {key: False}})
        with self.assertRaises(ValueError):
            cleanup.validate({k: scope | {"unwind_faults": 0} for k in observed})
        self.assertFalse(any("PartialBuffer" in name or "partial_buffer" in name
                             or "cleanup/" in name for name in native.CONSUMER_INPUTS))
