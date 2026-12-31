"""The paired Q14 driver must preserve selective and all-roots checks."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, native, q14, suite  # noqa: E402
from tools.incremental import Fact, Trial  # noqa: E402


def graph(value=b"one"):
    return {"M0": Fact(b"M0"), "credit": Fact(value, (("model", "M0"),)),
            "remaining": Fact(b"other", (("model", "M0"),))}


@dataclass(frozen=True)
class Probe:
    parent: int
    directory: Path | None = None
    fault: str = ""

    def __call__(self, selected, rows, calls):
        child = os.getpid() != self.parent
        if child and (rows or frozenset(selected) != q14.ROOTS):
            raise AssertionError("oracle received prior work or a partial selection")
        if self.directory is not None:
            # Exercise real overlap without relying on elapsed-time speed ratios.
            (self.directory / str(child)).touch(exist_ok=False)
            deadline = time.monotonic() + 10
            while not (self.directory / str(not child)).exists():
                if time.monotonic() > deadline:
                    raise AssertionError("no concurrent traversal")
                time.sleep(0.01)
        if child and self.fault == "timeout":
            raise subprocess.TimeoutExpired("kernel", 1)
        if child and self.fault == "failed":
            raise ValueError("isolated worker failed")
        if not child and self.fault == "foreground":
            raise ValueError("selective failed")
        for root in ("M0", *native.ENTRIES):
            if root in selected:
                calls.append(root)
                rows[root] = root.encode()
        if child and self.fault == "missing":
            rows.pop("remaining")
        return rows, b"wrong" if child and self.fault == "disagree" else b"same"


class PairedTests(unittest.TestCase):
    def pair(self, trial, run, *, changed=False, overlap=True):
        calls = []
        table = graph(b"revision") if changed else graph()
        observed = q14.paired(trial, table, run, calls, "q14.pair", "plan", overlap=overlap)
        return observed, calls

    @unittest.skipUnless(sys.platform == "linux", "spawned native measurements require Linux")
    def test_overlap_preserves_results_actual_work_and_deterministic_phase_order(self):
        sequential, parallel = Trial(), Trial()
        probe = Probe(os.getpid())
        baseline = self.pair(sequential, probe, overlap=False)
        with TemporaryDirectory() as directory:
            self.assertEqual(self.pair(parallel, Probe(os.getpid(), Path(directory))), baseline)
        for expected in (["credit"], []):
            samples = []
            serial = self.pair(sequential, probe, changed=True, overlap=False)

            def measure():
                actual = self.pair(parallel, probe, changed=True)
                self.assertEqual(actual, serial)
                self.assertEqual(actual[1], [expected, ["M0", "credit", "remaining"]])

            benchmark.sample(measure, {}, samples.append)
            benchmark.summarize(samples)
            _, selected, full = samples[0]["measurements"]
            self.assertEqual([selected["phase"], full["phase"]], ["q14.pair.selective", "q14.pair.full"])
            self.assertEqual(selected["details"]["selected"], expected)
            self.assertEqual(full["details"], dict(plans="plan", selected=sorted(q14.ROOTS), reused=[]))

    @unittest.skipUnless(sys.platform == "linux", "spawned native measurements require Linux")
    def test_worker_failure_is_never_an_empty_success(self):
        for fault, error in (("timeout", subprocess.TimeoutExpired), ("failed", ValueError),
                             ("foreground", ValueError), ("missing", ValueError)):
            with self.subTest(fault=fault):
                trial = Trial()
                self.pair(trial, Probe(os.getpid()), overlap=False)
                samples = []
                with self.assertRaises(error):
                    benchmark.sample(lambda: self.pair(trial, Probe(os.getpid(), fault=fault)), {}, samples.append)
                self.assertIsNone(trial.index)
                self.assertEqual(self.pair(trial, Probe(os.getpid()), overlap=False)[0]["reused"], [])
                if fault in ("timeout", "failed"):
                    row = samples[0]["measurements"][-1]
                    self.assertEqual((row["phase"], row["outcome"]), ("q14.pair.full", fault))

    @unittest.skipUnless(sys.platform == "linux", "spawned native measurements require Linux")
    def test_disagreement_disables_reuse(self):
        trial = Trial()
        with self.assertRaisesRegex(ValueError, "disagreement"):
            self.pair(trial, Probe(os.getpid(), fault="disagree"))
        self.assertTrue(trial.disabled)
        self.assertNotEqual(*trial.disagreement)
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.pair(trial, Probe(os.getpid()), overlap=False)

    def test_private_inputs_and_outputs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in ("source", "selected", "full"):
                (root / name).mkdir()
            source = root / "source"
            for name in (*q14.INPUTS, "Unknown.olean", "selection.json", "checked.json", "inventory.json"):
                (source / name).write_bytes(b"fixed")
            for work in (root / "selected", root / "full"):
                q14.copy_workspace(source, work)
                self.assertEqual({p.name for p in work.iterdir()}, set(q14.INPUTS))
                self.assertTrue({"M0.olean", "proofs.json", "credit.rs"} <= set(q14.INPUTS))
            (root / "selected/proofs.json").write_bytes(b"other")
            self.assertEqual((root / "full/proofs.json").read_bytes(), b"fixed")
            self.assertEqual((source / "proofs.json").read_bytes(), b"fixed")

    def test_isolated_check_uses_private_copy_and_rejects_different_output(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            staged = root / "consumer"
            staged.mkdir()
            for name in (*q14.INPUTS, "checked.json", "inventory.json", "selection.json"):
                (staged / name).write_bytes(b"[]")
            context = native.PacketCheck(root / "lean-bin", root / "lean", staged, b"[]")
            policy = native.model_policy(native.ROOT, staged)
            run = q14.Replay(context, policy, {}, "checker", {}, "subject", False)

            def worker(args, *, cwd, env, **kwargs):
                self.assertEqual(args[-2:], [context.compiler, "CheckPacket.lean"])
                self.assertNotEqual(cwd, staged)
                self.assertEqual(env["LEAN_PATH"], str(cwd))
                self.assertFalse((cwd / "selection.json").exists())
                self.assertEqual((cwd / "proofs.json").read_bytes(), context.packet)
                self.assertEqual((cwd / "inventory.json").read_bytes(), b"")
                (cwd / "checked.json").write_bytes(b"[1]")

            with patch.object(native, "source_identity", return_value="subject"), \
                    patch.object(native, "run_tool", side_effect=worker) as invoke:
                with self.assertRaisesRegex(ValueError, "differs from submitted packet"):
                    run(("M0",), {}, [])
                invoke.assert_called_once()
                (staged / "proofs.json").write_bytes(b"[2]")
                with self.assertRaisesRegex(ValueError, "changed Q14 replay inputs"):
                    run(("M0",), {}, [])
                invoke.assert_called_once()
            self.assertEqual(list(root.iterdir()), [staged])
            for name in ("checked.json", "inventory.json", "selection.json"):
                self.assertEqual((staged / name).read_bytes(), b"[]")

    @unittest.skipUnless(os.name == "posix", "requires symbolic links")
    def test_symlink_input_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / "source"
            source.mkdir()
            (root / "full").mkdir()
            for name in q14.INPUTS:
                if name != "credit.rs":
                    (source / name).write_bytes(b"fixed")
            (source / "credit.rs").symlink_to(source / "M0.olean")
            with self.assertRaisesRegex(ValueError, "invalid Q14 input"):
                q14.copy_workspace(source, root / "full")

    def test_worker_limit_and_affinity(self):
        for jobs, cpus, wanted in (("1", 4, False), ("2", 1, False), ("2", 2, True), ("3", 8, True)):
            with patch.dict(os.environ, LINURA_VERIFY_JOBS=jobs), \
                    patch.object(q14.multiprocessing, "parent_process", return_value=None), \
                    patch.object(os, "sched_getaffinity", return_value=set(range(cpus)), create=True), \
                    patch.object(os, "sysconf", return_value=131072, create=True), \
                    patch.object(suite, "capacity", side_effect=lambda cpus, *_: cpus):
                self.assertEqual(q14.parallel(), wanted)
        with patch.dict(os.environ, LINURA_VERIFY_JOBS="3"), \
                patch.object(q14.multiprocessing, "parent_process", return_value=object()), \
                patch.object(suite, "workers", return_value=3):
            self.assertFalse(q14.parallel())
        with patch.dict(os.environ, LINURA_VERIFY_JOBS="4"), self.assertRaises(ValueError):
            q14.parallel()

    def test_resource_limits_match_suite_slots(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, LINURA_VERIFY_JOBS="3"), \
                patch.object(q14.multiprocessing, "parent_process", return_value=None), \
                patch.object(os, "sched_getaffinity", create=True, return_value=set(range(8))), \
                patch.object(os, "sysconf", create=True, return_value=131072), \
                patch.object(suite, "Path", return_value=Path(directory)):
            self.assertTrue(q14.parallel())
            quota = Path(directory) / "cpu.max"
            quota.write_text("150000 100000", encoding="ascii")
            self.assertFalse(q14.parallel())
            quota.write_text("max 100000", encoding="ascii")
            (Path(directory) / "memory.high").write_text(str(4 << 30), encoding="ascii")
            self.assertFalse(q14.parallel())
