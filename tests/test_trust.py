"""Offline policy and recovery controls. make check repeats the lifecycle with Lean."""

from hashlib import sha256
import os
import shutil
import sys
import unittest
from unittest.mock import patch

from test_source_decision import SourceFixture
from tools import evidence, native, storage, trust, verification as api, verify

canonical = evidence.canonical


@unittest.skipUnless(sys.platform == "linux", "Linux policy locks")
class PolicyTests(SourceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.store = self.root / "evidence"
        self.authority = self.root / "consumer"
        self.candidate = self.root / "policy.json"
        self.active = self.authority / "current.json"
        self.data = b'{"format":"m0-proof-terms/1","terms":[]}'
        self.report["packet"] = sha256(self.data).hexdigest()
        self.results = self.complete(self.plans, self.data, self.report)
        self.snapshot = dict(format=api.FORMAT, operation="replay", plans=self.plans, evaluations=self.results)
        self.old = canonical(self.snapshot)
        storage.commit(self.store, self.data, self.old)
        self.saved = self.store / storage.manifest_name(self.old)
        self.proof = self.store / f"proof-{self.report['packet']}.json"
        self.clock = self.start(patch.object(trust.time, "time", return_value=100))
        self.driver = self.start(patch.object(native, "check", side_effect=self.check))
        self.policy = dict(format=trust.FORMAT, epoch=1, valid_from=100, expires=200,
                           checker=self.checker, plan=api.explain(self.saved)["plan"], revoked=[])
        self.install(0, 1)

    def start(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def check(self, command, **kwargs):
        if command == "plan-source":
            return self.plans, None
        self.assertEqual(command, "verify-source")
        self.assertEqual(kwargs["expected_plans"], canonical(self.plans))
        self.assertEqual(kwargs["packet_path"], self.proof)
        return self.plans, self.results

    def install(self, previous, epoch, **changes):
        self.candidate.write_bytes(canonical(dict(self.policy, epoch=epoch, **changes)))
        return api.activate(trust=self.authority, policy=self.candidate, previous_epoch=previous)

    def migrate(self, path=None):
        result = api.migrate(trust=self.authority, from_store=path or self.saved)
        return self.store / result["receipt"]

    def evaluate(self, path, action="evaluate"):
        return verify.execute("evaluate", trust=self.authority, action=action, from_store=path)

    def blocked(self, path, code, reason=None):
        report, status = self.evaluate(path)
        self.assertEqual((status, report["operation"]), (code, "error"))
        if reason:
            self.assertEqual(report["reason"], reason)
        self.assertNotIn("receipt", report)

    def test_migration_is_repeatable_but_never_skips_replay(self):
        receipt = self.migrate()
        self.assertEqual(receipt, self.migrate())
        result, status = self.evaluate(receipt)
        self.assertEqual((status, result["receipt"], result["epoch"]), (0, receipt.name, 1))
        self.assertEqual(self.driver.call_count, 6)
        self.assertEqual(self.saved.read_bytes(), self.old)
        self.assertEqual(self.proof.read_bytes(), self.data)
        self.assertEqual(api.explain(self.saved)["checker"], self.checker)
        self.assertIn(receipt.name, verify.human(result))
        self.assertIn("Proof check only", verify.human(self.snapshot))

    def test_missing_expired_and_future_policy(self):
        path = self.migrate()
        self.driver.reset_mock()
        for now in (99, 200, 201):
            self.clock.return_value = now
            self.blocked(path, 5, "TRUST_EXPIRED_OR_NOT_YET_VALID")
        self.active.unlink()
        self.blocked(path, 5, "TRUST_MISSING")
        self.driver.assert_not_called()

    def test_backup_never_restores_trust(self):
        receipt = self.migrate()
        backup = self.root / "backup"
        shutil.copytree(self.store, backup)
        self.install(1, 2, revoked=[self.checker])
        shutil.rmtree(self.store)
        shutil.copytree(backup, self.store)
        self.driver.reset_mock()
        self.blocked(receipt, 2, "REVOKED")
        with self.assertRaisesRegex(trust.Denied, "REVOKED"):
            self.migrate()
        self.driver.assert_not_called()
        self.assertEqual(self.saved.read_bytes(), self.old)

    def test_revoked_plan_and_packet(self):
        for epoch, key in enumerate((self.policy["plan"], self.report["packet"]), 2):
            self.install(epoch - 1, epoch, revoked=[key])
            with self.assertRaisesRegex(trust.Denied, "REVOKED"):
                self.migrate()
        self.driver.assert_not_called()

    def test_semantic_migration_and_checker_rollback(self):
        receipt = self.migrate()
        new_checker = "b" * 64
        old_plans = self.plans
        self.plans = api.source_decision.plan(self.root, self.build, self.subject, new_checker,
                                             native.HOST, native.ENTRIES)
        self.results = self.complete(self.plans, self.data, self.report, new_checker)
        self.install(1, 2, checker=new_checker, plan=api._plan_id(self.plans), revoked=[self.checker])
        self.blocked(receipt, 2, "STALE_RECEIPT")
        updated = self.migrate(receipt)
        self.assertNotEqual(receipt, updated)
        self.assertEqual(self.evaluate(updated)[1], 0)
        self.assertEqual(self.saved.read_bytes(), self.old)
        self.plans = old_plans
        self.blocked(updated, 2, "PLAN_MISMATCH")

    def test_cannot_install_rollback_or_concurrent_writer(self):
        self.install(1, 3)
        before = self.active.read_bytes()
        for previous, epoch in ((0, 4), (1, 4), (3, 3), (3, 2)):
            with self.assertRaises(ValueError):
                self.install(previous, epoch)
        with trust.locked(self.authority):
            with self.assertRaisesRegex(trust.Unavailable, "TRUST_BUSY"):
                self.install(3, 4)
        self.assertEqual(self.active.read_bytes(), before)

    def test_unapproved_checker_or_plan(self):
        self.install(1, 2, checker="0" * 64)
        with self.assertRaisesRegex(trust.Denied, "CHECKER_MISMATCH"):
            self.migrate()
        self.install(2, 3, plan="1" * 64)
        with self.assertRaises(native.PlanMismatch):
            self.migrate()
        self.assertTrue(all(c.args[0] == "plan-source" for c in self.driver.call_args_list))

    def test_epoch_change_between_kernel_and_use(self):
        receipt = self.migrate()

        def rotate(command, **kwargs):
            value = self.check(command, **kwargs)
            if command == "verify-source":
                self.install(1, 2)
            return value

        self.driver.side_effect = rotate
        self.blocked(receipt, 5, "TRUST_CHANGED")
        self.blocked(receipt, 2, "STALE_RECEIPT")

    def test_expiry_during_replay_cannot_publish(self):
        def expire(command, **kwargs):
            if command == "verify-source":
                self.clock.return_value = 200
            return self.check(command, **kwargs)

        self.driver.side_effect = expire
        with self.assertRaises(trust.Unavailable):
            self.migrate()
        self.assertFalse(list(self.store.glob("receipt-*")))

    def test_artifact_drift_after_replay(self):
        receipt = self.migrate()

        def replace(command, **kwargs):
            if command == "verify-source":
                self.proof.write_bytes(self.data + b" ")
            return self.check(command, **kwargs)

        self.driver.side_effect = replace
        self.blocked(receipt, 2)

    def test_no_implicit_downgrade_or_different_action(self):
        self.blocked(self.saved, 2)
        self.assertEqual(self.evaluate(self.saved, "deploy")[1], 2)
        self.driver.assert_not_called()
        receipt = self.migrate()
        self.assertEqual(self.evaluate(receipt, "deploy")[1], 2)
        with self.assertRaises(ValueError):
            api.migrate(from_store=self.saved, trust=self.store)
        (self.store / "policy").mkdir(mode=0o700)
        with self.assertRaises(ValueError):
            api.migrate(from_store=self.saved, trust=self.store / "policy")

    def test_revision_framing_and_bounds(self):
        base = canonical(dict(self.policy, epoch=2))
        for raw in (base + b" ", base[:-1], base.replace(b'"epoch":2', b'"epoch":1,"epoch":2'),
                    base.replace(b"policy/v1", b"policy/v2"), b" " * (trust.MAX_POLICY + 1),
                    base.replace(b'"epoch":2', b'"epoch":true'), base.replace(b'"epoch":2', b'"epoch":2.0'),
                    canonical(dict(self.policy, epoch=trust.MAX_EPOCH + 1)), canonical(dict(self.policy, extra=0)),
                    canonical(dict(self.policy, revoked=["a"*64, "a"*64]))):
            self.candidate.write_bytes(raw)
            with self.assertRaises(ValueError):
                api.activate(trust=self.authority, policy=self.candidate, previous_epoch=1)
            self.assertEqual(self.active.read_bytes(), canonical(self.policy))

    def test_corrupt_or_unknown_receipt_cannot_redirect_or_replay(self):
        receipt = self.migrate()
        self.driver.reset_mock()
        original = trust.read_record(receipt, 2048, "receipt", digits=19)
        for edit in (dict(action="publish"), dict(format="linura-verify.receipt/v3"), dict(epoch=2),
                     dict(previous="../secret"), dict(policy="invalid"), dict(extra="field")):
            raw = canonical(dict(original, **edit))
            path = self.store / f"receipt-{trust.digest(raw)}.json"
            path.write_bytes(raw)
            self.blocked(path, 2)
        self.saved.write_bytes(self.old + b" ")
        self.blocked(receipt, 2)
        self.driver.assert_not_called()

    def test_policy_paths_and_interrupted_publication(self):
        link = self.root / "link"
        link.symlink_to(self.authority, target_is_directory=True)
        with self.assertRaises(ValueError):
            api.migrate(trust=link, from_store=self.saved)
        os.chmod(self.authority, 0o755)
        with self.assertRaises(ValueError):
            self.migrate()
        os.chmod(self.authority, 0o700)
        with patch.object(storage.os, "replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.install(1, 2)
        self.assertEqual(self.active.read_bytes(), canonical(self.policy))
        self.assertEqual(len(list(self.authority.iterdir())), 1)

    def test_truncated_or_retargeted_policy_reports_are_never_success(self):
        receipt = self.migrate()
        good, code = self.evaluate(receipt)
        self.assertEqual(code, 0)
        for change in (dict(mode="production"), dict(action="deploy"), dict(policy=""),
                       dict(epoch=True), dict(format=trust.RECEIPT), dict(extra=0),
                       dict(receipt="receipt-" + "0" * 64 + ".json")):
            with patch.object(api, "evaluate", return_value=dict(good, **change)):
                self.blocked(receipt, 2)
        for operation in ("activate", "migrate", "evaluate"):
            with patch.object(api, operation, return_value=dict(operation=operation)):
                self.assertEqual(verify.execute(operation)[1], 2)

    def test_unsafe_policy_directory_after_replay(self):
        receipt = self.migrate()

        def expose(command, **kwargs):
            if command == "verify-source":
                os.chmod(self.authority, 0o755)
            return self.check(command, **kwargs)

        self.driver.side_effect = expose
        self.blocked(receipt, 2)

    def test_final_quarantine_and_checkout_drift(self):
        receipt = self.migrate()
        checkout = self.root / "checkout"
        native.copy_inputs(checkout, native.CONSUMER_INPUTS)
        policy = native.model_policy(checkout, checkout / "lean")
        incident = checkout / "target/quarantine" / policy

        def change(command, **kwargs):
            if command == "verify-source":
                if incident.exists():
                    incident.rmdir()
                    (checkout / "contracts/source-cases.json").write_bytes(b"changed")
                else:
                    incident.mkdir(parents=True)
            return self.check(command, **kwargs)

        self.driver.side_effect = change
        with patch.object(native, "ROOT", checkout):
            with self.assertRaisesRegex(ValueError, "quarantined"):
                api.evaluate(trust=self.authority, action="evaluate", from_store=receipt)
            with self.assertRaisesRegex(ValueError, "input changed"):
                api.evaluate(trust=self.authority, action="evaluate", from_store=receipt)

    def test_fabricated_predecessor_must_link_the_same_proof(self):
        receipt = self.migrate()
        record = trust.read_record(receipt, 2048, "receipt", digits=19)
        other = self.data + b" "
        self.report["packet"] = sha256(other).hexdigest()
        results = self.complete(self.plans, other, self.report)
        manifest = canonical(dict(self.snapshot, evaluations=results))
        storage.commit(self.store, other, manifest)
        raw = canonical(dict(record, previous=storage.manifest_name(manifest)))
        replacement = self.store / f"receipt-{trust.digest(raw)}.json"
        replacement.write_bytes(raw)
        self.driver.reset_mock()
        self.blocked(replacement, 2)
        self.driver.assert_not_called()
