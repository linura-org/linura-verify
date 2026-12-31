"""Adversarial tests for exclusive mutable references."""

from dataclasses import replace
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import mutable_checks as checks, native, shared_views  # noqa: E402
from tools.mutable_views import (  # noqa: E402
    FORMAT, acquire, close, initial, read, release, subject, update, write,
)


class MutableViewsTests(unittest.TestCase):
    def setUp(self):
        self.owner = initial(7, [10, 20, 30, 40])

    def test_disjoint_mutable_leases_update_only_their_ranges(self):
        left, owner = acquire(self.owner, 0, 2)
        right, owner = acquire(owner, 2, 2)
        self.assertIsNotNone(left)
        self.assertIsNotNone(right)
        owner = write(owner, left, 1, 99)
        owner = write(owner, right, 0, 88)
        self.assertEqual(owner.data, (10, 99, 88, 40))
        self.assertEqual(read(owner, left, 1), 99)
        self.assertEqual(read(owner, right, 0), 88)

    def test_overlapping_mutable_lease_is_rejected_without_state_change(self):
        first, owner = acquire(self.owner, 1, 2)
        second, unchanged = acquire(owner, 2, 1)
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(unchanged, owner)
        self.assertEqual(len(unchanged.leases), 1)

    def test_empty_ranges_are_nonoverlapping_but_still_live_handles(self):
        first, owner = acquire(self.owner, 2, 0)
        second, owner = acquire(owner, 2, 0)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertIsNone(read(owner, first, 0))
        self.assertIsNone(update(owner, 0, 1))
        owner = release(owner, first)
        owner = release(owner, second)
        self.assertIsNotNone(update(owner, 0, 1))

    def test_owner_update_and_close_are_blocked_by_any_live_lease(self):
        token, owner = acquire(self.owner, 0, 0)
        self.assertIsNone(update(owner, 3, 1))
        self.assertIsNone(close(owner))
        owner = release(owner, token)
        self.assertIsNotNone(close(owner))

    def test_stale_foreign_and_forged_handles_cannot_read_or_write(self):
        token, owner = acquire(self.owner, 0, 1)
        forged = type(token)(8, token.serial, token.start, token.count)
        stale_owner = release(owner, token)
        for current, key in ((owner, forged), (stale_owner, token)):
            self.assertIsNone(read(current, key, 0))
            self.assertIsNone(write(current, key, 0, 1))

    def test_empty_interior_both_orders_still_excludes_owner(self):
        for first, second in (((0, 4), (2, 0)), ((2, 0), (0, 4))):
            a, owner = acquire(self.owner, *first)
            b, owner = acquire(owner, *second)
            self.assertIsNotNone(a)
            self.assertIsNotNone(b)
            live, empty = (a, b) if a.count else (b, a)
            owner = write(owner, live, 2, 99)
            self.assertEqual(read(owner, live, 2), 99)
            self.assertIsNone(write(owner, empty, 0, 1))
            owner = release(owner, live)
            self.assertIsNone(update(owner, 0, 1))
            self.assertIsNone(close(owner))
            self.assertIsNotNone(close(release(owner, empty)))

    def test_forgery_requires_more_than_matching_fields(self):
        token, owner = acquire(initial(1, [4, 5, 6]), 0, 1)
        for changes in ({}, dict(start=2), dict(count=3), dict(owner=True), dict(serial=False),
                        dict(start=False), dict(count=True), dict(owner=1.0), dict(serial=0.0)):
            fake = replace(token, **changes)
            with self.subTest(changes=changes):
                self.assertIsNone(read(owner, fake, 0))
                self.assertIsNone(write(owner, fake, 0, 7))
                self.assertIsNone(release(owner, fake))
        current = write(owner, token, 0, 42)
        self.assertEqual(read(current, token, 0), 42)
        self.assertEqual(read(owner, token, 0), 4)

    def test_reacquisition_does_not_restore_returned_handles(self):
        old, owner = acquire(self.owner, 0, 1)
        free = release(owner, old)
        new, again = acquire(free, 0, 1)
        self.assertNotEqual(old.serial, new.serial)
        fresh, replacement = acquire(initial(7, self.owner.data), 0, 1)
        self.assertEqual(fresh.serial, old.serial)
        for current in (free, again, replacement):
            self.assertIsNone(read(current, old, 0))
            self.assertIsNone(write(current, old, 0, 1))
            self.assertIsNone(release(current, old))
        self.assertEqual(read(replacement, fresh, 0), 10)

    def test_all_small_spans_against_sets_of_indices(self):
        cases = 0
        for n in range(5):
            data = list(range(n))
            for a, b, c, d in product(range(n+2), repeat=4):
                first, one = acquire(initial(7, data), a, b)
                second, two = acquire(one, c, d)
                left = set(range(a, a+b)) if a+b <= n else set()
                right = set(range(c, c+d))
                self.assertEqual(first is not None, a+b <= n)
                self.assertEqual(second is not None, c+d <= n and left.isdisjoint(right))
                if second is None:
                    self.assertIs(one, two)
                for key, base, size in ((first, a, b), (second, c, d)):
                    if key is not None:
                        self.assertIsNone(write(two, key, size, 90))
                        for i in range(size):
                            after = write(two, key, i, 90)
                            expected = data.copy()
                            expected[base+i] = 90
                            self.assertEqual(after.data, tuple(expected))
                            self.assertEqual(read(after, key, i), 90)
                cases += 1
        self.assertEqual(cases, 2274)

    def test_byte_and_coordinate_boundaries(self):
        data = initial(0, [0]*256)
        with self.assertRaises(ValueError):
            initial(0, [0]*257)
        for start, count in ((False, 1), (0, True), (1.0, 0)):
            with self.assertRaises(ValueError):
                acquire(data, start, count)
        self.assertIsNone(acquire(data, 2**64-1, 1)[0])
        last, data = acquire(data, 255, 1)
        self.assertEqual(read(write(data, last, 0, 255), last, 0), 255)
        self.assertIsNone(write(data, last, False, 0))
        for bad in (-1, 256, True):
            with self.assertRaises(ValueError):
                write(data, last, 0, bad)

    def test_owner_replacement_does_not_revive_old_lease(self):
        token, owner = acquire(self.owner, 0, 1)
        dead = close(release(owner, token))
        self.assertIsNone(acquire(dead, 0, 1)[0])
        self.assertIsNone(read(dead, token, 0))

    def test_invalid_ranges_values_and_identity_fail_closed(self):
        for start, count in ((-1, 0), (0, -1)):
            with self.subTest(start=start, count=count), self.assertRaises(ValueError):
                acquire(self.owner, start, count)
        for start, count in ((5, 0), (4, 1)):
            with self.subTest(start=start, count=count):
                token, unchanged = acquire(self.owner, start, count)
                self.assertIsNone(token)
                self.assertEqual(unchanged, self.owner)
        with self.assertRaises(ValueError):
            initial(1, [256])
        self.assertIsNone(write(self.owner, None, 0, 1))

    def test_subject_identity_changes_on_semantic_state_change(self):
        token, changed = acquire(self.owner, 0, 1)
        self.assertIsNotNone(token)
        self.assertNotEqual(subject(self.owner), subject(changed))
        self.assertEqual(FORMAT, "linura-verify.mutable-views/v1")


class MutableReplayTests(unittest.TestCase):
    def test_transcript_retains_both_values_and_owner(self):
        expected = bytes([2, 3, 2, 41, 1, 2, 201, 2, 41, 1, 2, 201, 2, 202,
                          2, 202, 201, 22, 202, 60, 1, 249, 22, 202, 60])
        self.assertEqual(checks.observe(4, 0, 2, 2, 2, 0, 0), expected)
        self.assertEqual(checks.observe(4, 0, 2, 2, 2, 0, 1)[14:16], bytes([2, 201]))
        self.assertEqual(checks.observe(4, 0, 4, 2, 0, 0, 0)[14:16], bytes([1, 0]))
        self.assertEqual(checks.observe(4, 0, 4, 2, 1, 0, 0)[14:16], bytes([0, 0]))

    def test_required_measurements_and_independence(self):
        data, expected = checks.corpus()
        self.assertEqual(len(data), 24400*7)
        self.assertEqual(len(expected), sum(2 * (n+2)**5 * (17+2*n) for n in range(5)))
        row = checks.measurement(checks.sources(native.ROOT), data, expected)
        self.assertEqual(row["controls"], ["valid", "E0502", "E0505", "E0382", "E0515"])
        checks.validate(dict.fromkeys(checks.PHASES, row))
        for name in checks.PHASES:
            with self.assertRaises(ValueError):
                checks.validate({p: row for p in checks.PHASES if p != name})
        for change in (dict(subject="f"*64), dict(batch="f"*64), dict(controls=[]), dict(trials=1)):
            with self.assertRaises(ValueError):
                checks.validate(dict.fromkeys(checks.PHASES, row | change))
        paths = {"tools/mutable_checks.py", "tools/mutable_views.py", "profiles/mutable/views.rs",
                 "profiles/mutable/corpus.rs", "lean/MutableViews.lean", "lean/MutableViewsTests.lean"}
        self.assertTrue(paths.isdisjoint(native.CONSUMER_INPUTS))
        for code in checks.CONTROLS:
            self.assertNotEqual(checks.CONTROLS[code], shared_views.CONTROLS[code])


if __name__ == "__main__":
    unittest.main()
