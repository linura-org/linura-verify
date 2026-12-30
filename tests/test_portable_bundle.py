"""Adversarial tests for portable bundle evolution controls."""

import unittest

from tools.portable_bundle import (
    body_digest, decode, encode, migrate, replay_required,
)


class PortableBundleTests(unittest.TestCase):
    def setUp(self):
        self.body = {"claims": ["D", "F"], "target": "credit"}
        self.v1 = encode(self.body)

    def test_round_trip_is_canonical(self):
        self.assertEqual(decode(self.v1)["body"], self.body)
        self.assertFalse(replay_required(self.v1, self.v1))

    def test_unknown_critical_extension_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown critical"):
            encode(self.body, extensions=[{
                "name": "x-future", "critical": True, "value": "required",
            }])

    def test_noncritical_extension_survives_migration(self):
        ext = [{"name": "x-note", "critical": False, "value": "preserve"}]
        migrated = migrate(encode(self.body, extensions=ext))
        result = decode(migrated)
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["extensions"], ext)
        self.assertTrue(result["migration"]["replay_required"])
        self.assertTrue(replay_required(self.v1, migrated))
        self.assertEqual(body_digest(self.v1), body_digest(migrated))

    def test_migration_cannot_change_body_identity(self):
        migrated = migrate(self.v1)
        self.assertEqual(body_digest(self.v1), body_digest(migrated))

    def test_unknown_top_level_field_is_invalid(self):
        with self.assertRaises(ValueError):
            decode(b'{"body":{},"extensions":[],"format":"linura-verify.portable-bundle/v1",'
                   b'"revision":1,"surprise":true}\n')

    def test_stale_migration_is_invalid(self):
        with self.assertRaisesRegex(ValueError, "unsupported migration"):
            encode(self.body, revision=2, migration={
                "from": 1, "to": 2, "replay_required": False,
            })

    def test_reordered_or_duplicate_extensions_are_invalid(self):
        extensions = [
            {"name": "x-a", "critical": False, "value": 1},
            {"name": "x-a", "critical": False, "value": 2},
        ]
        with self.assertRaisesRegex(ValueError, "unordered or duplicate"):
            encode(self.body, extensions=extensions)

    def test_truncated_and_noncanonical_bytes_are_invalid(self):
        with self.assertRaises(ValueError):
            decode(self.v1[:-1])
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            decode(b'{"format":"linura-verify.portable-bundle/v1","revision":1,'
                   b'"body":{},"extensions":[]}\n'.replace(b'"body":{}', b'"body": { }'))


if __name__ == "__main__":
    unittest.main()
