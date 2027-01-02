"""Group 8 retains every independent check, including failure and pressure paths."""

from concurrent.futures.process import BrokenProcessPool
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import artifact_equivalence, benchmark, cold, evidence, native, storage, suite, verification  # noqa: E402


def details(name):
    if name == "j12.cold":
        from tools import cold_selection
        return cold_selection.scope("a" * 64, cold_selection.contract(cold_selection.inputs(native.ROOT)))
    if name == "i4.matrix":
        return dict(entries=5)
    if name == "i5.history":
        return dict(revisions=2, targets=2)
    if name in ("s0.transport", "s0.compare", "s4.reproduction"):
        return dict(plan="a" * 64, packet="b" * 64, entries=2, report="c" * 64)
    return dict(plan="a" * 64, packet="b" * 64, entries=2, goals=12, proof_bytes=50, manifest_bytes=30)


def measurement(name):
    return dict(phase=name, details=details(name), outcome="completed", wall_ns=1, cpu_ns=1)


class ReplayInputs(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.enterContext(redirect_stdout(StringIO()))
        self.data = b'{"terms":[]}'

    def test_scoped_roots_and_environment(self):
        for model in (False, True):
            root = self.root / str(model)
            cold.inputs(root, model=model)
            expected = set(native.CONSUMER_INPUTS)
            if model:
                expected -= set(native.SOURCE_INPUTS)
            self.assertEqual({str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}, expected)
            with patch.dict(os.environ, {"LINURA_VERIFY_OBJECTS": "diagnostic", "LEAN_PATH": "unexpected"}):
                env = cold.environment(root, model=model)
                self.assertNotIn("LINURA_VERIFY_OBJECTS", env)
                self.assertNotIn("LEAN_PATH", env)
                self.assertEqual(Path(env["TMPDIR"]), root / "scratch")
            for path in cold.ABSENT:
                bad = root / path
                bad.touch()
                with self.assertRaisesRegex(ValueError, "unexpected cold"):
                    cold.inputs(root, model=model)
                bad.unlink()

    def test_real_store_retained_without_original_or_producer(self):
        plans = {"entry": {"graph": {"nodes": [1]}}}
        plan = evidence.canonical(dict(format=verification.FORMAT, operation="plan", plans=plans))
        checked = b"reviewed"
        calls = []

        def invoke(command, *args):
            calls.append(command)
            self.assertFalse((self.root / "target" / native.PACKET.name).exists())
            if command == "plan":
                return plan
            self.assertEqual(args, ("--packet", "reviewed.json", "--expect-plan", "plan.json", "--store", "evidence"))
            self.assertEqual((self.root / "reviewed.json").read_bytes(), self.data)
            self.assertEqual((self.root / "plan.json").read_bytes(), plan)
            storage.commit(self.root / "evidence", self.data, checked)
            return checked

        with (patch.object(cold, "source", return_value=(plans, b"line")),
              patch.object(cold, "cli", return_value=invoke), patch.object(verification, "inspect_snapshot"),
              patch.object(cold.portable_checks, "prepare", return_value={}) as transport):
            trial = cold.prepare(self.root, self.data)
        self.assertEqual(calls, ["plan", "replay"])
        transport.assert_called_once()
        self.assertFalse((self.root / "reviewed.json").exists())
        self.assertFalse((self.root / "target" / native.PACKET.name).exists())
        self.assertEqual(trial.checked, checked)
        saved = self.root / "evidence" / storage.manifest_name(checked)
        self.assertEqual(saved.read_bytes(), trial.checked)
        with self.assertRaisesRegex(ValueError, "stored and direct"):
            cold.recover(self.root, lambda *args: b"stale", saved, trial)
        (self.root / "reviewed.json").write_bytes(trial.packet)
        with self.assertRaisesRegex(ValueError, "unexpected recovery"):
            cold.recover(self.root, self.fail, saved, trial)

    def test_bad_preparation_stops_before_workers(self):
        plans = {"entry": {"graph": {"nodes": []}}}
        rows = []
        with (patch.object(cold, "source", return_value=(plans, b"line")),
              patch.object(cold, "cli", return_value=lambda *args: b"other plan"),
              patch.object(cold, "schedule") as downstream, benchmark.collect(rows),
              self.assertRaisesRegex(ValueError, "plans differ")):
            native.cold_replay(self.data)
        downstream.assert_not_called()
        self.assertEqual([(r["phase"], r["outcome"]) for r in rows],
                         [("r0.standalone_plan", "completed"), ("r0.plan", "failed")])

    def test_isolated_qualification_and_invalidation(self):
        plans = {"entry": {"graph": {"nodes": []}}}
        trial = cold.Trial(plans, b"", b"plan", b"saved", self.data, {})

        def inspect(root, call, saved, actual):
            self.assertEqual(actual, trial)
            self.assertFalse((root / "consumer").exists())
            self.assertEqual(saved.read_bytes(), trial.checked)
            self.assertEqual(native.read_packet(root / "target" / native.PACKET.name), self.data)
            proof, = saved.parent.glob("proof-*.json")
            self.assertEqual(proof.read_bytes(), self.data)
            proof.write_bytes(b"changed")
            saved.write_bytes(b"changed")

        with (patch.object(cold, "qualify", side_effect=inspect) as qualify,
              patch.object(cold, "invalidate", side_effect=inspect) as invalidate):
            cold.run_job("qualification", self.root / "first", trial)
            cold.run_job("invalidation", self.root / "second", trial)
            qualify.assert_called_once()
            invalidate.assert_called_once()


@unittest.skipUnless(sys.platform == "linux", "The offline suite targets Linux")
class Consumers(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.enterContext(redirect_stdout(StringIO()))

    def test_capacity_respects_disk_worker_and_unreviewed_pin(self):
        with patch.object(suite, "workers", return_value=3), patch.object(cold.shutil, "disk_usage") as disk:
            for n in range(5):
                disk.return_value.free = cold.RESERVE + cold.EXTRACTION * n
                self.assertEqual(cold.slots(self.root), max(1, min(n, 3)))
            with patch.object(native, "lean_pin", return_value=("new", "0" * 64, "new.tar.zst")):
                self.assertEqual(cold.slots(self.root), 1)
            with patch.object(suite, "workers", return_value=1):
                self.assertEqual(cold.slots(self.root), 1)

    def test_io_pressure_only_affects_dispatch(self):
        for value, expected in (("34.99", False), ("35.00", True), ("100", True), ("NaN", True),
                                ("bad", True), ("-1", True)):
            with patch.object(Path, "read_text", return_value=f"some avg10={value} avg60=2.00\n"):
                self.assertEqual(cold.io_busy(), expected)
        with patch.object(Path, "read_text", side_effect=FileNotFoundError):
            self.assertFalse(cold.io_busy())
        with patch.object(Path, "read_text", side_effect=PermissionError):
            self.assertTrue(cold.io_busy())

    def test_serial_and_parallel_artifacts_and_accounting(self):
        # The real fork pool and scheduler exercise process isolation.
        # The barrier requires simultaneous execution on the second run.
        def exercise(capacity, busy, root):
            barrier = multiprocessing.get_context("fork").Barrier(2, timeout=10)
            root.mkdir()

            def run(name, job, trial):
                if capacity == 2 and not busy and name in ("recovery", "history"):
                    barrier.wait()
                for label in cold.JOBS[name]:
                    with benchmark.phase(label, **details(label)):
                        pass
                job.write_bytes(evidence.canonical(list(cold.JOBS[name])))
                job.chmod(0o644)

            rows = []
            with (patch.object(cold, "slots", return_value=capacity), patch.object(cold, "run_job", run),
                  patch.object(suite, "memory_busy", return_value=busy == "memory"),
                  patch.object(cold, "io_busy", return_value=busy == "io"), benchmark.collect(rows)):
                timing = cold.schedule(root, None, [measurement(name) for name in cold.PREPARE])
            self.assertEqual(timing["overlap_ns"] > 0, capacity == 2 and not busy)
            self.assertEqual(timing["io_backoffs"] > 0, busy == "io")
            return [(row["phase"], row["details"], row["outcome"]) for row in rows]

        first = exercise(1, False, self.root / "serial")
        self.assertEqual([r[0] for r in first], [
            "m0.cold", "j12.cold", "r0.cold", *cold.PREPARE, *cold.JOBS["recovery"], "i4.matrix", "i5.history",
            "r0.qualification", "r0.invalidation", "r0.refutation"])
        self.assertEqual(len(set(r[0] for r in first)), len(first))
        for busy in (False, "memory", "io"):
            other = self.root / str(busy)
            self.assertEqual(exercise(2, busy, other), first)
            report = artifact_equivalence.compare(self.root / "serial", other)
            self.assertEqual(report["file_count"], len(cold.JOBS))

    def test_comparison_requires_real_overlap_and_matching_materialized_outputs(self):
        def sample(folder, mode):
            folder.mkdir()
            path = folder / "scope"
            path.write_bytes(b"same" if mode == "compiled" else payload)
            path.chmod(0o644)
            slots = int(os.environ["LINURA_VERIFY_JOBS"])
            return dict(preparation=dict(details=dict(digest="a" * 64)),
                        jobs=dict(slots=slots, occupied_ns=occupied, elapsed_ns=10,
                                  overlap_ns=0 if slots == 1 else overlap))

        with (patch.object(cold, "slots", return_value=2), patch.object(cold, "sample", sample),
              patch.dict(os.environ, LINURA_VERIFY_JOBS="3"), patch.object(benchmark, "workload", return_value="b" * 64)):
            occupied, overlap, payload = 12, 2, b"same"
            self.assertTrue(cold.compare()["agreement"]["equivalent"])
            payload = b"changed"
            with self.assertRaisesRegex(ValueError, "differ"):
                cold.compare()
            occupied = 10
            with self.assertRaisesRegex(ValueError, "concurrency"):
                cold.compare()
            occupied, overlap = 12, 0
            with self.assertRaisesRegex(ValueError, "concurrency"):
                cold.compare()
            self.assertEqual(os.environ["LINURA_VERIFY_JOBS"], "3")

    def test_partial_or_mixed_scope_is_invalid(self):
        names = cold.ordered(dict(cold.JOBS, prepare=cold.PREPARE))
        rows = [measurement(name) for name in names]
        cold.validate(rows)
        for incomplete in (rows[:-1], list(reversed(rows)), [*rows, rows[0]]):
            with self.assertRaises(ValueError):
                cold.validate(incomplete)
        for name in ("r0.refutation", "r0.deny.revoked", "r0.standalone_plan", "r0.qualification"):
            wrong = [measurement(label) for label in names]
            wrong[names.index(name)]["details"]["plan"] = "0" * 64
            with self.assertRaises(ValueError):
                cold.validate(wrong)
        for name in ("s0.transport", "s0.compare", "s4.reproduction", "i4.matrix", "i5.history", "j12.cold"):
            for key in details(name):
                wrong = [measurement(label) for label in names]
                wrong[names.index(name)]["details"][key] = True
                with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                    cold.validate(wrong)
        for name in ("s0.transport", "s0.compare", "s4.reproduction"):
            rows[names.index(name)]["details"]["packet"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "inconsistent scope"):
            cold.validate(rows)

    def test_interruption_pressure_and_incomplete_measurements(self):
        for error in (KeyboardInterrupt(), TimeoutError(), MemoryError(), OSError("unavailable")):
            with patch.object(cold, "run_job", side_effect=error):
                _, _, value, observed = cold.worker("model", self.root, None)
                self.assertIsNone(value)
                self.assertIs(observed, error)
        with patch.object(cold, "run_job"):
            self.assertIsInstance(cold.worker("model", self.root, None)[-1], ValueError)

    def test_abrupt_exit_is_fatal(self):
        def die(*args):
            os._exit(79)

        with (patch.object(cold, "run_job", die), patch.object(cold, "slots", return_value=1),
              self.assertRaises(BrokenProcessPool)):
            cold.schedule(self.root, None, [])

    def test_sealed_input_is_rechecked_and_full_fallback_is_preserved(self):
        archive = self.root / "cache"
        data = b"verified fixture"
        archive.write_bytes(data)
        pin = sha256(data).hexdigest()
        self.assertTrue(native.replay_members(*native.lean_pin()[:2]))
        self.assertFalse(native.replay_members("4.37.1", "f" * 64))

        def extract(args, *, stdin, **kwargs):
            self.assertEqual(stdin.read(), data)
            self.assertTrue(kwargs["check"])
            self.assertIn("lean-4.37.1-linux/lib/lean/*.olean*", args)
            self.assertIn("lean-4.37.1-linux/lib/lean/*.ir*", args)
            with self.assertRaises(OSError):
                os.write(stdin.fileno(), b"modified")

        with (patch.object(native, "archive_path", return_value=archive),
              patch.object(native, "REPLAY_TOOLCHAIN", ("4.37.1", pin)),
              patch.object(subprocess, "run", side_effect=extract) as tar):
            args = (self.root, "4.37.1", pin, "archive")
            native.extract_lean(*args, consumer=True)
            tar.assert_called_once()
            archive.write_bytes(b"corrupted")
            with self.assertRaisesRegex(ValueError, "checksum"):
                native.extract_lean(*args, consumer=True)
            tar.assert_called_once()
            archive.write_bytes(data)
            tar.side_effect = subprocess.CalledProcessError(1, ["tar"])
            with self.assertRaises(subprocess.CalledProcessError):
                native.extract_lean(*args, consumer=True)
            self.assertEqual(tar.call_count, 2)
            tar.side_effect = None
            native.extract_lean(*args)
            self.assertNotIn("stdin", tar.call_args.kwargs)
            self.assertNotIn("--wildcards", tar.call_args.args[0])
