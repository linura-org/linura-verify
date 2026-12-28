"""Local publication and recovery. Only the native check executes Lean."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_source_decision import SourceFixture
from tools import evidence, native, storage, verification as api, verify


@unittest.skipUnless(sys.platform == "linux", "local Linux store")
class StorageTests(SourceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.store = self.root / "store"
        self.path_in = self.root / "input.json"
        self.data = b'{"format":"m0-proof-terms/1","terms":[]}'
        self.path_in.write_bytes(self.data)
        self.report["packet"] = sha256(self.data).hexdigest()
        self.results = self.complete(self.plans, self.data, self.report)
        self.snapshot = dict(format=api.FORMAT, operation="replay", plans=self.plans, evaluations=self.results)
        self.manifest = evidence.canonical(self.snapshot)
        self.saved = self.store / storage.manifest_name(self.manifest)
        self.proof = self.store / f"proof-{self.report['packet']}.json"

    def test_roundtrip_requires_fresh_replay(self):
        with patch.object(native, "check", return_value=(self.plans, self.results)) as driver:
            self.assertEqual(api.replay(self.path_in, store=self.store), self.snapshot)
            self.assertEqual(self.saved.read_bytes(), self.manifest)
            self.assertEqual(self.proof.read_bytes(), self.data)
            self.path_in.unlink()
            self.assertEqual(api.replay(from_store=self.saved), self.snapshot)
            driver.assert_called_with("verify-source", packet_path=self.proof,
                                      expected_plans=evidence.canonical(self.plans), diagnostics=False)
            driver.side_effect = subprocess.TimeoutExpired([], 1)
            report, status = verify.execute("replay", from_store=self.saved)
            self.assertEqual(driver.call_count, 3)
            self.assertEqual(status, 5)
            self.assertNotIn("evaluations", report)

    def test_missing_changed_or_misnamed_object_cannot_fall_back(self):
        with patch.object(native, "PACKET", self.path_in), patch.object(native, "check") as driver:
            storage.commit(self.store, self.data, self.manifest)
            for path in (self.proof, self.saved):
                original = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    api.replay(from_store=self.saved)
                path.write_bytes(original + b" ")
                with self.assertRaises(ValueError):
                    api.replay(from_store=self.saved)
                path.write_bytes(original)
            other = self.store / ("replay-" + "f" * 64 + ".json")
            other.write_bytes(self.manifest)
            with self.assertRaisesRegex(ValueError, "identity"):
                api.replay(from_store=other)
            self.proof.write_bytes(b'{"format":"m0-proof-terms/1","terms":[[]]}')
            with self.assertRaisesRegex(ValueError, "changed proof packet"):
                api.replay(from_store=self.saved)
            driver.assert_not_called()

    def test_conflicting_plan_or_packet_prevents_replay(self):
        storage.commit(self.store, self.data, self.manifest)
        self.values["credit"] = [[1, 2, 3]]
        self.path.write_bytes(evidence.canonical(self.values))
        plan = self.root / "new.json"
        plan.write_bytes(evidence.canonical(dict(format=api.FORMAT, operation="plan", plans=self.plan())))
        with patch.object(native, "check") as driver:
            with self.assertRaises(native.PlanMismatch):
                api.replay(from_store=self.saved, expected_plan=plan)
            with self.assertRaises(ValueError):
                api.replay(self.path_in, from_store=self.saved)
            driver.assert_not_called()
            driver.return_value = self.plan(), self.results
            with self.assertRaises(native.PlanMismatch):
                api.replay(from_store=self.saved)

    def test_failed_replay_cannot_publish(self):
        for result in ((self.plans, {}), (self.plans, self.results)):
            with patch.object(native, "check", return_value=result):
                self.path_in.write_bytes(b'{"format":"m0-proof-terms/1","terms":[[]]}')
                with self.assertRaises(ValueError):
                    api.replay(self.path_in, store=self.store)
                self.assertFalse(self.store.exists())

    def test_interrupted_manifest_and_retry(self):
        link = os.link

        def interrupt(src, dst):
            if dst == self.saved:
                raise OSError("disk full")
            return link(src, dst)

        with patch.object(os, "link", side_effect=interrupt), patch.object(
                native, "check", return_value=(self.plans, self.results)):
            error, code = verify.execute("replay", packet=self.path_in, store=self.store)
            self.assertEqual(code, 1)
            self.assertNotIn("evaluations", error)
        self.assertEqual(list(self.store.iterdir()), [self.proof])
        storage.commit(self.store, self.data, self.manifest)
        self.assertEqual(self.saved.read_bytes(), self.manifest)
        self.assertEqual(self.proof.read_bytes(), self.data)

    def test_concurrent_identical_and_conflicting_publications(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(storage.commit, self.store, self.data, self.manifest) for _ in range(24)]
            for future in futures:
                future.result()
        self.assertEqual(set(self.store.iterdir()), {self.proof, self.saved})
        for path in (self.proof, self.saved):
            with self.assertRaisesRegex(ValueError, "conflicting"):
                storage.publish(path, b"other")
        self.assertEqual(self.proof.read_bytes(), self.data)
        self.assertEqual(self.saved.read_bytes(), self.manifest)

    def test_private_store_and_no_redirects(self):
        root = self.root / "unsafe"
        root.mkdir()
        root.chmod(0o755)
        alias = self.root / "alias"
        alias.symlink_to(root, target_is_directory=True)
        for path in (root, alias, alias / "child"):
            with self.assertRaises(ValueError):
                storage.commit(path, self.data, self.manifest)
        self.assertEqual(list(root.iterdir()), [])
        storage.directory(self.store, create=True)
        self.proof.symlink_to(self.path_in)
        with self.assertRaises(ValueError):
            storage.commit(self.store, self.data, self.manifest)
        self.assertFalse(self.saved.exists())

    def test_parent_symlink_loop_is_a_structured_failure(self):
        loop = self.root / "loop"
        loop.symlink_to(loop)
        report, code = verify.execute("replay", from_store=loop / "store" / "record")
        self.assertEqual((code, report["reason"]), (2, "INVALID_INPUT_OR_EVIDENCE"))

    def test_sync_failure_never_reports_success(self):
        for failed_sync in range(1, 6):
            store = self.root / f"sync-{failed_sync}"
            failures = [None] * (failed_sync - 1) + [OSError("sync failed")]
            with (patch.object(os, "fsync", side_effect=failures),
                  patch.object(native, "check", return_value=(self.plans, self.results))):
                error, code = verify.execute("replay", packet=self.path_in, store=store)
                self.assertEqual(code, 1)
                self.assertNotIn("evaluations", error)
            manifest = store / self.saved.name
            if manifest.exists():
                self.assertEqual(manifest.read_bytes(), self.manifest)
                self.assertEqual((store / self.proof.name).read_bytes(), self.data)
            storage.commit(store, self.data, self.manifest)
            self.assertEqual(manifest.read_bytes(), self.manifest)

    def test_restart_cannot_reset_an_attempt(self):
        script = """
from pathlib import Path
import sys
sys.path.insert(0,sys.argv[1])
from tools import storage
try:
    storage.reserve(Path(sys.argv[2]), 'fixed-job')
except ValueError as exc:
    if str(exc) != 'proof job already attempted':
        raise
    sys.exit(2)
"""
        args = [sys.executable, "-I", "-B", "-c", script, native.ROOT, self.store]
        self.assertEqual(subprocess.run(args, timeout=10).returncode, 0)
        self.assertEqual(subprocess.run(args, timeout=10).returncode, 2)

    def test_killed_writer_leaves_previous_record_and_no_new_manifest(self):
        storage.commit(self.store, self.data, self.manifest)
        script = """
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from tools import storage
link = os.link
def killed(src,dst):
    if dst.name.startswith("replay-"):
        os.kill(os.getpid(), 9)
    link(src,dst)
os.link=killed
storage.commit(Path(sys.argv[2]), b'new', b'interrupted')
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-c", script, native.ROOT, self.store], timeout=10)
        self.assertEqual(result.returncode, -9)
        self.assertEqual(list(self.store.glob("replay-*.json")), [self.saved])
        self.assertEqual(self.saved.read_bytes(), self.manifest)
        self.assertEqual(self.proof.read_bytes(), self.data)
        with patch.object(native, "check", return_value=(self.plans, self.results)):
            self.assertEqual(api.replay(from_store=self.saved), self.snapshot)

    def test_named_job_survives_producer_failure_and_restart(self):
        with (patch.object(native, "PACKET", self.path_in),
              patch.dict(os.environ, LINURA_VERIFY_JOB="example-1"),
              patch.object(native, "lean_phase", side_effect=subprocess.TimeoutExpired([], 1)) as worker):
            with self.assertRaises(subprocess.TimeoutExpired):
                native.proof_commands("lean", self.root, self.root, "proofs")
            with self.assertRaisesRegex(ValueError, "already attempted"):
                native.proof_commands("lean", self.root, self.root, "proofs")
            worker.assert_called_once()
            worker.side_effect = None
            self.assertEqual(native.proof_commands("lean", self.root, self.root, "verify"), self.data)
            self.assertEqual(worker.call_args.kwargs["packet"], self.data)

    def test_only_one_concurrent_attempt_per_named_job(self):
        def enter(_):
            try:
                storage.reserve(self.store, "build")
            except ValueError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(enter, range(24))), 1)
        for job in ("", "..", "../another", "/", "x" * 65):
            with self.assertRaises(ValueError):
                storage.reserve(self.store, job)
