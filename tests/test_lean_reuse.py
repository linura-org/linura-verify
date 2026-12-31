"""One suite's trusted Lean dependency builds never turn into reusable verdicts."""

from dataclasses import replace
from pathlib import Path
from hashlib import sha256
import os
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import benchmark, lean_reuse as reuse, native  # noqa: E402


@unittest.skipUnless(sys.platform == "linux", "Linux diagnostic compiler workspaces")
class DiagnosticCompilation(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name).resolve()
        self.root = self.out / "source"
        self.source = self.root / "lean"
        self.source.mkdir(parents=True)
        # Do not make edits to these modules depend on updating a reuse pin.
        pins = {}
        for name in ("SliceBounds", "LengthField", "FixedBuffer", "FifoHistory"):
            data = f"-- test source {name}\n".encode()
            (self.source / f"{name}.lean").write_bytes(data)
            pins[name] = sha256(data).hexdigest()
        self.assertEqual(pins.keys(), reuse._SOURCES.keys())
        allowlist = patch.dict(reuse._SOURCES, pins)
        allowlist.start()
        self.addCleanup(allowlist.stop)
        self.compiler = self.out / "lean"
        self.compiler.write_bytes(b"test compiler")
        self.flags = [self.compiler, "-DwarningAsError=true"]

    def compile(self, args, *, cwd, env):
        self.assertEqual(args, [*self.flags, "-o", Path(args[-1]).stem + ".olean", args[-1]])
        self.assertEqual(env["LEAN_PATH"], str(cwd))
        self.assertEqual((cwd / args[-1]).read_bytes(), (self.source / args[-1]).read_bytes())
        (cwd / args[-2]).write_bytes(b"olean:" + args[-1].encode())

    def prepare(self):
        with patch.object(native, "run_tool", side_effect=self.compile) as run:
            snapshot = reuse.prepare(self.compiler, self.root, self.out)
        self.assertEqual([x.args[0][-1] for x in run.call_args_list],
                         ["SliceBounds.lean", "LengthField.lean", "FixedBuffer.lean", "FifoHistory.lean"])
        self.assertFalse(any(c.kwargs["cwd"].exists() for c in run.call_args_list))
        return snapshot

    def stage(self, work, name):
        work.mkdir(exist_ok=True)
        native.lean_tools(self.compiler, self.source, work)[0](name)

    def restore(self, work, name="SliceBounds", *, flags=None, env=None):
        return reuse.restore(self.compiler, self.source, work, flags or self.flags, name,
                             env=env or reuse.incremental_build.environment(work))

    def configure_bundle(self):
        compiler = self.out / "toolchain/bin/lean"
        compiler.parent.mkdir(parents=True)
        self.compiler.rename(compiler)
        self.compiler = compiler
        self.flags[0] = compiler
        sources = {name: (self.source / f"{name}.lean").read_bytes() for name in reuse._SOURCES}
        objects = {name: f"olean:{name}.lean".encode() for name in sources}
        cache = reuse.incremental_build
        self.runner = self.out / "runner"
        self.runner.mkdir(mode=0o700)
        for context in (
            patch.dict(os.environ, RUNNER_TEMP=str(self.out), LINURA_VERIFY_OBJECTS=str(self.runner)),
            patch.object(cache.platform, "machine", return_value="x86_64"),
            patch.object(native, "lean_pin", return_value=cache._ARCHIVE),
            patch.multiple(cache, _SOURCES=reuse.replay.identity(sources),
                           _OBJECTS={k: (len(v), sha256(v).hexdigest()) for k, v in objects.items()},
                           _COMPILER=sha256(compiler.read_bytes()).hexdigest()),
        ):
            context.start()
            self.addCleanup(context.stop)

    def test_cold_and_restored_build_use_the_same_verified_objects(self):
        self.configure_bundle()
        compare = reuse.artifact_equivalence.compare
        with patch.object(reuse.artifact_equivalence, "compare", wraps=compare) as audit:
            fresh = self.prepare()
            audit.assert_called_once()
            self.assertFalse(any(path.exists() for path in audit.call_args.args))
            inventory = reuse.artifact_equivalence.inventory
            with patch.object(native, "run_tool") as run, \
                    patch.object(reuse.artifact_equivalence, "inventory", wraps=inventory) as pinned:
                restored = reuse.prepare(self.compiler, self.root, self.out)
                run.assert_not_called()
                pinned.assert_called_once()
                self.assertFalse(pinned.call_args.args[0].exists())
            audit.assert_called_once()
        self.assertEqual((fresh.origin, restored.origin), ("compiled", "restored"))
        self.assertEqual(fresh.objects, restored.objects)
        self.assertEqual(fresh.digest, restored.digest)
        self.assertIsNone(reuse._active.get())

    def test_warm_inventory_uses_reviewed_pins_independent_of_loaded_snapshot(self):
        self.configure_bundle()
        altered = dict(self.prepare().objects)
        altered["FifoHistory"] = b"!" + altered["FifoHistory"][1:]
        with patch.object(reuse.incremental_build, "load", return_value=altered), \
                patch.object(native, "run_tool") as run, self.assertRaisesRegex(ValueError, "reviewed object pins"):
            reuse.prepare(self.compiler, self.root, self.out)
        run.assert_not_called()
        self.assertFalse(any(self.out.rglob("*.olean")))
        self.assertIsNone(reuse._active.get())

    def test_comparison_failure_stops_publication_and_releases_scratch(self):
        self.configure_bundle()
        restore = reuse.restore

        def faulty(*args, **kwargs):
            result = restore(*args, **kwargs)
            if args[4] == "FifoHistory":
                path = args[2] / "FifoHistory.olean"
                if fault == "extra":
                    (args[2] / "Other.olean").write_bytes(b"stale")
                elif fault == "mode":
                    path.chmod(0o755)
                else:
                    path.write_bytes(b"!" + path.read_bytes()[1:])
            return result

        cache_file = self.runner / reuse.incremental_build._FILE
        for warm in (False, True):
            if warm:
                self.prepare()
                original = cache_file.read_bytes()
            for fault, reason in (("bytes", "artifacts differ"), ("mode", "different diagnostic"),
                                  ("extra", "unexpected diagnostic")):
                with self.subTest(warm=warm, fault=fault), patch.object(reuse, "restore", side_effect=faulty), \
                        self.assertRaisesRegex(ValueError, reason):
                    if warm:
                        with patch.object(native, "run_tool", side_effect=AssertionError):
                            reuse.prepare(self.compiler, self.root, self.out)
                    else:
                        self.prepare()
                if warm:
                    self.assertEqual(cache_file.read_bytes(), original)
                else:
                    self.assertEqual(list(self.runner.iterdir()), [])
                self.assertFalse(any(self.out.rglob("*.olean")))
                self.assertIsNone(reuse._active.get())

    def test_workload_includes_sources_driver_and_pins_outside_replay(self):
        with patch.object(benchmark, "identity", wraps=benchmark.identity) as identity:
            benchmark.workload(ROOT)
        workload = identity.call_args.args[0]
        self.assertTrue({"tools/lean_reuse.py", "tools/artifact_equivalence.py", "tools/native.py", "lean-toolchain",
                         "tools/lean-linux.sha256"} <= workload.keys())
        modules = {f"lean/{name}.lean" for name in reuse._SOURCES}
        self.assertTrue(modules <= workload.keys())
        drivers = {"tools/lean_reuse.py", "tools/artifact_equivalence.py"}
        self.assertTrue((modules | drivers).isdisjoint(native.CONSUMER_INPUTS))

    def test_failed_build_has_no_partial_snapshot_or_persistent_objects(self):
        def fail_second(args, *, cwd, env):
            self.compile(args, cwd=cwd, env=env)
            if args[-1] == "LengthField.lean":
                raise TimeoutError("compilation interrupted")

        with patch.object(native, "run_tool", side_effect=fail_second), self.assertRaises(TimeoutError):
            reuse.prepare(self.compiler, self.root, self.out)
        self.assertFalse(any(self.out.rglob("*.olean")))
        self.assertFalse(self.restore(self.out / "buffer"))
        self.prepare()

    def test_native_driver_builds_everything_except_scoped_dependencies(self):
        work = self.out / "parser"
        work.mkdir()
        (self.source / "LengthFieldTests.lean").write_bytes(b"-- test driver")
        stage, build, isolated, execute = native.lean_tools(self.compiler, self.source, work)
        with reuse.activate(self.prepare()), patch.object(native, "run_tool") as run:
            build("SliceBounds")
            build("LengthField")
            run.assert_not_called()
            self.assertTrue((work / "LengthField.olean").is_file())
            driver = stage("LengthFieldTests")
            execute(driver, cwd=work)
            isolated(driver)
            self.assertEqual(run.call_args_list[0].args[0], [*self.flags, "--run", driver])
            self.assertIn(ROOT / "tools/isolate.py", run.call_args_list[1].args[0])
        with reuse.activate(None), patch.object(native, "run_tool") as run:
            build("SliceBounds")
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], [*self.flags, "-o", "SliceBounds.olean", "SliceBounds.lean"])

    def test_exact_diagnostic_prefixes_with_isolated_copies(self):
        snapshot = self.prepare()
        count = 0
        with reuse.activate(snapshot):
            for folder, prefix in reuse._PREFIXES.items():
                work = self.out / folder
                for name in prefix:
                    self.stage(work, name)
                    self.assertTrue(self.restore(work, name))
                    self.assertEqual((work / f"{name}.olean").read_bytes(),
                                     f"olean:{name}.lean".encode())
                    count += 1
                self.assertFalse(self.restore(work, prefix[-1] + "Tests"))
            self.assertEqual(count, 27)
            self.assertEqual(len(reuse._PREFIXES), 16)
            self.assertFalse(self.restore(self.out / "lifetime", "FifoHistory"))
            self.assertFalse(self.restore(self.out / "cleanup", "OwnedBuffer"))
            (self.out / "parser/SliceBounds.olean").write_bytes(b"changed by one job")
            self.assertEqual((self.out / "sequences/SliceBounds.olean").read_bytes(), b"olean:SliceBounds.lean")
            self.assertFalse(self.restore(self.out / "buffer", "FifoHistory"))

    def test_no_ambient_reuse_or_replay_and_no_reuse_across_runs(self):
        work = self.out / "parser"
        snapshot = self.prepare()
        self.assertFalse(self.restore(work))
        with self.assertRaises(RuntimeError):
            with reuse.activate(snapshot):
                for folder in ("compiled", "consumer", "producer", "a1", "trial", "cold"):
                    self.assertFalse(self.restore(self.out / folder))
                for name in (*native.CONSUMER, *native.SOURCE_MODULES, "ProofWriter", "ArithmeticProofs"):
                    self.assertFalse(self.restore(work, name))
                with self.assertRaises(ValueError):
                    self.restore(self.out / "another-run/parser")
                raise RuntimeError("cancel job")
        self.assertFalse(self.restore(work))
        self.assertIsNot(self.prepare(), snapshot)

    def test_changed_import_disables_preparation_before_compilation(self):
        (self.source / "LengthField.lean").write_text("import ArithmeticProofs\n")
        with patch.object(native, "run_tool") as run:
            snapshot = reuse.prepare(self.compiler, self.root, self.out)
            self.assertIsNone(snapshot)
            run.assert_not_called()
        with reuse.activate(snapshot):
            self.assertFalse(self.restore(self.out / "parser"))

    def test_reject_context_substitutions(self):
        work = self.out / "parser"
        self.stage(work, "SliceBounds")
        with reuse.activate(self.prepare()):
            env = reuse.incremental_build.environment(work)
            for key, value in (("LEAN_PATH", "."), ("TMPDIR", "/tmp"), ("LEAN_SRC_PATH", "/tmp")):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    self.restore(work, env=env | {key: value})
            with self.assertRaises(ValueError):
                self.restore(work, flags=[*self.flags, "-DwarningAsError=false"])
            with patch.object(native, "lean_pin", return_value=("4", "0"*64, "other")), self.assertRaises(ValueError):
                self.restore(work)
            with patch.object(native, "source_checker", return_value="0" * 64), self.assertRaises(ValueError):
                self.restore(work)
            self.compiler.write_bytes(b"changed compiler")
            with self.assertRaises(ValueError):
                self.restore(work)
        self.assertFalse((work / "SliceBounds.olean").exists())

    def test_no_worker_output_substitution_or_shadow_imports(self):
        work = self.out / "buffer"
        self.stage(work, "SliceBounds")
        with reuse.activate(self.prepare()):
            for name in ("SliceBounds.olean", "Init.olean", "Lean.olean.private", "plugin.so"):
                path = work / name
                path.write_bytes(b"worker artifact")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.restore(work)
                self.assertEqual(path.read_bytes(), b"worker artifact")
                path.unlink()
            path = work / "SliceBounds.olean"
            path.symlink_to(self.compiler)
            with self.assertRaises(ValueError):
                self.restore(work)
            self.assertEqual(self.compiler.read_bytes(), b"test compiler")

    def test_recheck_all_transitive_sources_and_object_bytes(self):
        work = self.out / "ownership"
        with reuse.activate(self.prepare()):
            for name in ("SliceBounds", "LengthField", "FixedBuffer"):
                self.stage(work, name)
                if name != "FixedBuffer":
                    self.assertTrue(self.restore(work, name))
            for path in (self.source / "SliceBounds.lean", work / "SliceBounds.lean",
                         work / "SliceBounds.olean", work / "LengthField.olean", work / "FixedBuffer.lean"):
                old = path.read_bytes()
                path.write_bytes(old + b"!")
                with self.subTest(path=path), self.assertRaises(ValueError):
                    self.restore(work, "FixedBuffer")
                self.assertFalse((work / "FixedBuffer.olean").exists())
                path.write_bytes(old)

    def test_snapshot_rejects_artifact_substitution(self):
        snapshot = self.prepare()
        work = self.out / "parser"
        self.stage(work, "SliceBounds")
        objects = dict(snapshot.objects)
        objects["SliceBounds"] = objects["LengthField"]
        with reuse.activate(replace(snapshot, objects=tuple(objects.items()))), self.assertRaises(ValueError):
            self.restore(work)

    def test_coordinator_requires_exact_fresh_regular_outputs(self):
        def bad(args, *, cwd, env):
            self.compile(args, cwd=cwd, env=env)
            path = cwd / args[-2]
            if fault == "sidecar":
                (cwd / "extra.olean").touch()
            elif fault == "redirect":
                path.unlink()
                path.symlink_to(self.compiler)
            elif fault == "changed source":
                (cwd / args[-1]).write_bytes(b"changed")
            elif fault == "path dependent":
                path.write_bytes(b"olean:" + bytes(cwd))
            elif fault == "missing":
                path.unlink()
            else:
                path.write_bytes(b"bad")

        for fault in ("sidecar", "redirect", "changed source", "path dependent", "missing", "malformed"):
            with self.subTest(fault=fault), patch.object(native, "run_tool", side_effect=bad), \
                    self.assertRaises(ValueError):
                reuse.prepare(self.compiler, self.root, self.out)
