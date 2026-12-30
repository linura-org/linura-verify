"""Adversarial tests for exclusive mutable references."""

import unittest

from tools.mutable_views import (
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


if __name__ == "__main__":
    unittest.main()
