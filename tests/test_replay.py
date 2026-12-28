"""Post-kernel policy and evidence retention. The native suite supplies actual checked rows."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import replay  # noqa: E402


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name).resolve() / "incidents"
        self.policy = replay.identity({"model": b"reviewed"})
        self.rows = [dict(root=r, model=m, safe=s, axioms=["propext"]) for r, m, s in replay.ROOTS]

    def audit(self, rows, policy=None):
        return replay.reconcile(rows, b"retained", policy or self.policy, self.store)

    def test_inventory_input_limits_and_duplicate_keys(self):
        path = self.store.parent / "inventory.json"
        path.write_text(json.dumps(self.rows), encoding="ascii")
        self.assertEqual(replay.read_inventory(path.parent), self.rows)
        for raw in (b"", b" " * 8193, b"[" * 9 + b"]" * 9,
                    b'{"root":"a","root":"b"}', b'"' + b"a" * 257 + b'"'):
            with self.subTest(raw=raw[:30]), self.assertRaises(ValueError):
                path.write_bytes(raw)
                replay.read_inventory(path.parent)

    def test_refutation_separate_from_other_models(self):
        self.assertEqual(self.audit(self.rows), {"Fixtures.creditModel": "PROVED",
                                                "Fixtures.remainingModel": "PROVED",
                                                "Fixtures.badGuard": "REFUTED"})
        self.assertFalse(self.store.exists())

    def test_conflict_preserves_both_findings_and_stops_reuse(self):
        rows = self.rows + [dict(self.rows[-1], safe=True)]
        for order in (rows, rows[::-1]):
            with self.assertRaisesRegex(ValueError, "INVALID PROOF_AND_REFUTATION"):
                self.audit(order)
        cases = list((self.store / self.policy).glob("case-*"))
        self.assertEqual(len(cases), 2)
        for case in cases:
            self.assertEqual((case / "packet.json").read_bytes(), b"retained")
            self.assertIn(json.loads((case / "findings.json").read_text()), [rows, rows[::-1]])
        with self.assertRaisesRegex(ValueError, "quarantined"):
            self.audit(self.rows)
        changed = replay.identity({"model": b"changed"})
        self.assertNotEqual(changed, self.policy)
        self.audit(self.rows, changed)

    def test_partial_record_blocks_reuse(self):
        (self.store / self.policy).mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "quarantined"):
            self.audit(self.rows)

    def test_wrong_inventory_fails_closed(self):
        for change in (dict(axioms=["sorryAx"]), dict(safe=1), dict(model="other"),
                       dict(root="other"), dict(extra=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.audit([dict(self.rows[0], **change), *self.rows[1:]])
        for rows in (self.rows[:2], self.rows[::-1], self.rows * 2, []):
            with self.assertRaises(ValueError):
                self.audit(rows)

    def test_identity_covers_names_and_bytes(self):
        self.assertNotEqual(self.policy, replay.identity({"subject": b"reviewed"}))
        self.assertNotEqual(self.policy, replay.identity({"model": b"reviewed\n"}))
        self.assertEqual(replay.identity({"a": b"1", "b": b"2"}), replay.identity({"b": b"2", "a": b"1"}))
