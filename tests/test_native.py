"""Build contract checks that run even on a Python-only host."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import native  # noqa: E402


class BuildTests(unittest.TestCase):
    def test_release_pins(self):
        native.lean_pin()
        native.rust_pin()

    def test_staged_fixture_is_exact_and_unambiguous(self):
        fixture = Path("contracts/arithmetic-v1.json")
        original = (ROOT / fixture).read_bytes()
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "checkout"
            (source / fixture).parent.mkdir(parents=True)
            for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml"):
                (source / name).touch()
            with patch.object(native, "ROOT", source):
                (source / fixture).write_bytes(original)
                staged = native.stage_sources(Path(tmp) / "work")
                self.assertEqual((staged / fixture).read_bytes(), original)
                for text, reason in (
                    ('{"m":{"result":0,"result":1}}', "Duplicate JSON key"),
                    ('["byte",1.0]', "integer"),
                    ('["slot",1e0]', "integer"),
                    ('{"registry_revision":NaN}', "integer"),
                ):
                    with self.subTest(text=text), self.assertRaisesRegex(ValueError, reason):
                        (source / fixture).write_text(text, encoding="ascii")
                        native.stage_sources(Path(tmp) / "work")

    def test_source_consumer_needs_metadata_and_stable_bytes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            native.copy_inputs(root, native.SOURCE_INPUTS)
            with self.assertRaisesRegex(ValueError, "missing R0 metadata"):
                native.check_units(root, lambda *args: None, "fixture")

            def compiler(*args):
                self.assertIn("overflow-checks=yes", args)
                self.assertIn("--edition=2024", args)
                self.assertIn(native.HOST, args)
                args[-1].write_bytes(b"metadata")
                args[-3].write_bytes(b"changed")

            with self.assertRaisesRegex(ValueError, "source changed"):
                native.check_units(root, compiler, "fixture")

    def test_standalone_replay_refuses_changed_scope_before_rustc(self):
        with TemporaryDirectory() as tmp, patch.object(native, "run_tool") as run:
            root = Path(tmp).resolve()
            native.copy_inputs(root, native.SOURCE_INPUTS)
            path = root / "contracts/arithmetic-v1.json"
            contract = json.loads(path.read_bytes())
            for patch_data in ({"layers": dict(contract["layers"], L4="outside")},
                               {"registry_revision": True}, {"profile": "unknown"},
                               {"models": []}, {"extra": 0}):
                path.write_text(json.dumps(dict(contract, **patch_data)), encoding="ascii")
                with self.subTest(fields=patch_data.keys()), self.assertRaises(ValueError):
                    native.check_units(root, run, "test")
            run.assert_not_called()

    def test_source_limit_applies_before_copy_and_drift_blocks_the_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            unit = "crates/arithmetic-fixtures/src/remaining.rs"
            native.copy_inputs(root, [unit])
            native.check_snapshot(root, [unit])
            (root / unit).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "input changed"):
                native.check_snapshot(root, [unit])
            (root / unit).write_bytes(b" " * 65537)
            with patch.object(native, "ROOT", root), self.assertRaisesRegex(ValueError, "INCONCLUSIVE"):
                native.copy_inputs(root / "staged", [unit])
            self.assertFalse((root / "staged" / unit).exists())

    def test_source_inventory_is_complete_scoped_and_bound_to_rustc(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            native.copy_inputs(root, native.SOURCE_INPUTS)
            build = native.check_units(root, lambda *args: args[-1].write_bytes(b"metadata"), "test")
            work = root / "lean"
            (work / "arithmetic-v1.json").write_bytes((root / "contracts/arithmetic-v1.json").read_bytes())
            cases = (root / "contracts/source-cases.json").read_bytes()
            (work / "source-cases.json").write_bytes(cases)
            rows = []
            for name in native.ENTRIES:
                unit = f"{name}.rs"
                (work / unit).write_bytes((root / "crates" / native.PACKAGE / "src" / unit).read_bytes())
                rows.append(dict(root=f"Replay.{name}Bridge", model=f"Fixtures.{name}Model",
                                 spec=f"Fixtures.{name}", witnesses=f"Fixtures.{name}Cases",
                                 axioms=["propext"], cases=json.loads(cases)[name]))

            def report(value, inputs=build, policy="policy"):
                (work / "inventory.json").write_text(json.dumps(value), encoding="ascii")
                return native.source_report(work, b"packet", policy, inputs)

            baseline = report(rows)
            self.assertEqual(baseline["scope"], "R0")
            self.assertEqual(baseline["packet"], sha256(b"packet").hexdigest())
            self.assertNotEqual(baseline["subject"], report(rows, policy="other")["subject"])
            for change in (dict(rust="other"), dict(flags=["overflow-checks=no"])):
                self.assertNotEqual(baseline["subject"], report(rows, dict(build, **change))["subject"])
            for bad in ([], rows[::-1], rows[:1], rows * 2, [rows[0], rows[0]],
                        [dict(rows[0], spec=rows[1]["spec"]), rows[1]],
                        [dict(rows[0], axioms=["sorryAx"]), rows[1]],
                        [dict(rows[0], extra=True), rows[1]]):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    report(bad)
            (work / "remaining.rs").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "differs from rustc"):
                report(rows)

    def test_source_replay_cannot_fall_back_to_model_only(self):
        with patch.object(native, "lean_phase") as phase:
            with self.assertRaisesRegex(ValueError, "scope"):
                native.proof_commands("lean", ROOT, ROOT, "verify-source")
            phase.assert_not_called()

    def test_consumers_are_separate_from_production(self):
        calls = []

        def command(args, *, cwd, **kwargs):
            calls.append(args[-1])
            self.assertFalse((cwd / "Cargo.toml").exists())
            self.assertFalse((cwd / "lean/ProofExport.lean").exists())
            self.assertFalse((cwd / "lean/ArithmeticProofs.lean").exists())
            packet = cwd / "target" / native.PACKET.name
            if args[-1] == "plan-source":
                self.assertFalse(packet.exists())
            else:
                self.assertEqual(packet.read_bytes(), b"fixture")
            for relative in native.SOURCE_INPUTS:
                self.assertEqual((cwd / relative).exists(), args[-1] != "verify")
            if kwargs.get("capture_errors"):
                fixture = "contracts/source-cases.json"
                original = json.loads((ROOT / fixture).read_bytes())
                mutated = json.loads((cwd / fixture).read_bytes())
                self.assertNotEqual(original["remaining"][0][2], mutated["remaining"][0][2])
                raise subprocess.CalledProcessError(1, args, output=b"unproved remaining clause")
            return b"R0 plan {}\n"

        # Exercise the actual independent checkouts in the original order.
        # The scheduler and CLI handoff are tested separately in test_cold.
        from tools import cold
        changed = json.loads((ROOT / "contracts/source-cases.json").read_bytes())["remaining"]
        changed[0][2] = (changed[0][2] + 1) % 256
        plan = {"remaining": {"request": {"contract": "original"}, "graph": {"nodes": []}}}
        revised = {"remaining": {"request": {"contract": "changed"}, "statements": {"F": {"cases": changed}}}}
        with (TemporaryDirectory() as tmp, patch.object(native, "run_tool", side_effect=command),
              patch("builtins.print"),
              patch.object(native, "check_source_output", side_effect=[plan, plan, revised])):
            base = Path(tmp).resolve()
            trial = cold.Trial(plan, b"R0 plan {}", b"", b"", b"fixture", {})
            cold.run_job("model", base / "model", trial)
            root = base / "recovery"
            cold.inputs(root)
            plans, line = cold.source(root, cold.environment(root), "plan-source")
            self.assertEqual((plans, line), (trial.plans, trial.line))
            cold.run_job("source", base / "source", trial)
            cold.run_job("refutation", base / "refutation", trial)
        self.assertEqual(calls, ["verify", "plan-source", "verify-source", "verify-source"])

    def test_documented_digest(self):
        # Derive the byte stream independently of both driver code and Python fixtures.
        data = bytes(value for a in range(256) for b in range(256)
                     for value in (min(255, a + b), max(0, a - b)))
        guide = (ROOT / "docs/engineering.md").read_text(encoding="utf-8")
        self.assertIn(sha256(data).hexdigest(), guide)
        native.check_corpus("Python formulas", data)

    def test_output_length(self):
        for length in (0, 131071, 131073):
            with self.assertRaisesRegex(ValueError, "expected 131072"):
                native.check_corpus("fixture", bytes(length))

    def test_first_difference(self):
        data = bytearray(131072)
        data[0] = 1
        with self.assertRaisesRegex(ValueError, r"credit\(0, 0\) returned 1, expected 0"):
            native.check_corpus("fixture", data)

    def test_second_operation(self):
        data = bytearray(131072)
        data[1] = 1
        with self.assertRaisesRegex(ValueError, r"remaining\(0, 0\) returned 1, expected 0"):
            native.check_corpus("fixture", data)

    def test_workspace_boundary(self):
        crate = ROOT / "crates/arithmetic-fixtures"
        target = {"kind": ["bin"], "edition": "2024", "name": "arithmetic-fixtures",
                  "test": True, "src_path": str(crate / "src/main.rs")}
        package = {"name": "arithmetic-fixtures", "edition": "2024", "publish": [],
                   "manifest_path": str(crate / "Cargo.toml"),
                   "source": None, "dependencies": [], "targets": [target]}
        native.check_workspace({"packages": [package]}, ROOT)
        for patch in ({"dependencies": ["other"]}, {"edition": "2021"}, {"publish": None},
                      {"targets": [target, {"kind": ["custom-build"]}]}, {"manifest_path": "other"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                native.check_workspace({"packages": [dict(package, **patch)]}, ROOT)
        for change in ({"name": "other"}, {"test": False}, {"src_path": "other.rs"},
                       {"required-features": ["optional"]}, {"edition": "2021"}):
            changed = dict(package, targets=[dict(target, **change)])
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "entry point"):
                native.check_workspace({"packages": [changed]}, ROOT)


class ReplayTests(unittest.TestCase):
    def test_every_producer_import_stays_inside_the_worker(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            modules = []

            def run(args, **kwargs):
                if args[-1] not in ("ArithmeticProofs.lean", "ProofWriter.lean", "M0Tests.lean", "ProofExport.lean"):
                    return
                self.assertEqual(args[:-1], [sys.executable, "-I", "-B", ROOT / "tools/isolate.py", "lean"])
                self.assertTrue(kwargs["capture_errors"])
                self.assertEqual(kwargs["limit"], 65536)
                modules.append(args[-1])
                if args[-1] in ("ArithmeticProofs.lean", "ProofWriter.lean"):
                    (work / "compiled" / Path(args[-1]).with_suffix(".olean")).write_bytes(b"producer module")
                else:
                    self.assertEqual((work / "ArithmeticProofs.olean").read_bytes(), b"producer module")
                if args[-1] == "ProofExport.lean":
                    (work / "proofs.json").write_bytes(b'"packet"')

            with patch.object(native, "run_tool", side_effect=run), patch.object(native, "check_corpus"):
                self.assertEqual(native.lean_phase("lean", ROOT / "lean", work, tests=True), b'"packet"')
            self.assertEqual(modules, ["ArithmeticProofs.lean", "ProofWriter.lean", "M0Tests.lean", "ProofExport.lean"])

    def test_producer_cannot_publish_unexpected_files_or_retry_unrestricted(self):
        for extra in (True, False):
            with self.subTest(extra=extra), TemporaryDirectory() as tmp:
                work = Path(tmp).resolve()
                attempts = []

                def run(args, **kwargs):
                    if args[-1] == "ArithmeticProofs.lean":
                        attempts.append(args)
                        if not extra:
                            raise subprocess.CalledProcessError(1, args)
                        (work / "compiled/ArithmeticProofs.olean").write_bytes(b"module")
                        (work / "compiled/other").touch()

                with patch.object(native, "run_tool", side_effect=run), self.assertRaises(ValueError):
                    native.lean_phase("lean", ROOT / "lean", work)
                self.assertEqual(len(attempts), 1)
                self.assertFalse((work / "proofs.json").exists())

    def test_packet_bounds_and_publication(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "target" / "packet"
            with self.assertRaisesRegex(ValueError, "regular M0"):
                native.read_packet(path)
            for size in (0, native.MAX_PACKET + 1):
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(bytes(size))
                with self.assertRaisesRegex(ValueError, "oversized"):
                    native.read_packet(path)
            native.publish_packet(path, b'"first"')
            native.publish_packet(path, b'"second"')
            self.assertEqual(native.read_packet(path), b'"second"')
            path.write_bytes(b"[" + b"0," * ((native.MAX_PACKET - 4) // 2) + b"10]")
            self.assertEqual(len(native.read_packet(path)), native.MAX_PACKET)
            path.write_bytes(b"\xff")
            with self.assertRaises(UnicodeDecodeError):
                native.read_packet(path)

    def test_packet_token_limits_before_lean(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "packet"
            for good, bad in (
                (b"[" * 16 + b"]" * 16, b"[" * 17 + b"]" * 17),
                (b"1" * 78, b"1" * 79),
                (b'"' + b"x" * 1024 + b'"', b'"' + b"x" * 1025 + b'"'),
                (b'"' + b'\\"' * 512 + b'"', b'"' + b'\\"' * 513 + b'"'),
                (b'"[1e20]"', b"[1e20]"),
                (b"[]", b"["),
            ):
                with self.subTest(bad=bad[:20]):
                    path.write_bytes(good)
                    self.assertEqual(native.read_packet(path), good)
                    path.write_bytes(bad)
                    with self.assertRaises(ValueError):
                        native.read_packet(path)

    def test_interrupted_publication_preserves_last_packet(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "packet"
            path.write_bytes(b'"prior"')
            with patch.object(Path, "replace", side_effect=OSError("interrupted")):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    native.publish_packet(path, b'"new"')
            self.assertEqual(native.read_packet(path), b'"prior"')
            self.assertEqual(list(path.parent.iterdir()), [path])

    @unittest.skipUnless(os.name == "posix", "packet path checks need POSIX links and FIFOs")
    def test_reject_redirected_or_nonregular_packets(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            original = root / "packet"
            original.write_bytes(b"prior")
            (root / "alias").symlink_to(original)
            (root / "dir").symlink_to(root, target_is_directory=True)
            os.mkfifo(root / "pipe")
            for path in (root / "alias", root / "dir" / "packet", root / "pipe"):
                with self.subTest(path=path):
                    with self.assertRaisesRegex(ValueError, "regular M0"):
                        native.read_packet(path)
                    with self.assertRaisesRegex(ValueError, "redirected"):
                        native.publish_packet(path, b"new")
            self.assertEqual(original.read_bytes(), b"prior")

    def test_replay_requires_fresh_complete_output(self):
        for output, reason in ((None, "complete replay"), (b"other", "differs")):
            with self.subTest(output=output), TemporaryDirectory() as tmp:
                work = Path(tmp).resolve()
                with patch.object(native, "run_tool") as run:
                    def finish(args, **kwargs):
                        if args[-1] == "CheckPacket.lean" and output is not None:
                            (work / "checked.json").write_bytes(output)
                    run.side_effect = finish
                    with self.assertRaisesRegex(ValueError, reason):
                        native.lean_phase("lean", ROOT / "lean", work, packet=b"fixture")
                    (work / "checked.json").write_bytes(b"fixture")
                    with self.assertRaisesRegex(ValueError, "Stale replay"):
                        native.lean_phase("lean", ROOT / "lean", work, packet=b"fixture")

    def test_wrong_lean_version_stops_before_replay(self):
        with (patch.object(native, "extract_lean", return_value="lean"),
              patch.object(native, "run_tool", return_value=b"Lean (version 0.0.0, fake)"),
              patch.object(native, "proof_commands") as replay):
            with self.assertRaisesRegex(ValueError, "Unexpected compiler"):
                native.check("verify")
            replay.assert_not_called()

    def test_saved_packet_is_rechecked_without_regeneration(self):
        with TemporaryDirectory() as tmp, patch.object(native, "lean_phase") as phase:
            root = Path(tmp).resolve()
            path = root / "packet"
            phase.side_effect = [b'"export"', None, ValueError("rejected")]
            with patch.object(native, "PACKET", path):
                native.proof_commands("lean", root, root, "proofs")
                self.assertEqual(path.read_bytes(), b'"export"')
                self.assertEqual(phase.call_args.kwargs["packet"], path.read_bytes())
                path.write_bytes(b'"changed"')
                with self.assertRaisesRegex(ValueError, "rejected"):
                    native.proof_commands("lean", root, root, "verify")
                self.assertEqual(phase.call_args.kwargs["packet"], b'"changed"')
                self.assertEqual(phase.call_count, 3)

    def test_standalone_replay_excludes_producer_and_test_modules(self):
        with TemporaryDirectory() as tmp, patch.object(native, "run_tool") as run:
            root = Path(tmp).resolve()
            source = root / "lean"
            source.mkdir()
            modules = native.CONSUMER
            for module in modules:
                (source / f"{module}.lean").touch()
            packet = root / "saved"
            packet.write_bytes(b'"fixture"')

            def finish(args, *, env, cwd, **options):
                if args[-1] == "CheckPacket.lean":
                    (cwd / "checked.json").write_bytes((cwd / "proofs.json").read_bytes())

            run.side_effect = finish
            with patch.object(native, "PACKET", packet), patch.object(native.replay, "audit") as audit:
                native.proof_commands("lean", source, root, "verify")
                audit.assert_called_once()
            self.assertEqual([call.args[0][-1] for call in run.call_args_list],
                             [f"{m}.lean" for m in modules])
            for call in run.call_args_list:
                self.assertEqual(call.kwargs["env"]["LEAN_PATH"], str(call.kwargs["cwd"]))

    def test_producer_is_gone_before_replay_and_failure_prevents_publication(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            packet = root / "saved"
            packet.write_bytes(b"prior")
            producer = None

            def phase(compiler, source, work, *, packet=None, tests=False, bridges=False):
                nonlocal producer
                if packet is None:
                    producer = work
                    (work / "ArithmeticProofs.olean").touch()
                    return b"candidate"
                self.assertEqual(packet, b"candidate")
                self.assertFalse(producer.exists())
                raise ValueError("rejected")

            with patch.object(native, "PACKET", packet), patch.object(native, "lean_phase", phase):
                with self.assertRaisesRegex(ValueError, "rejected"):
                    native.proof_commands("lean", root, root, "proofs")
            self.assertEqual(packet.read_bytes(), b"prior")


class InstallationTests(unittest.TestCase):
    def test_verified_copy(self):
        with TemporaryDirectory() as tmp:
            data = b"fixture" * 160000
            cached = Path(tmp) / "archive"
            cached.write_bytes(data)
            staged = Path(tmp) / "copy"
            with staged.open("xb") as stream:
                native.verify_archive(cached, sha256(data).hexdigest(), stream)
            cached.write_bytes(b"other")
            self.assertEqual(staged.read_bytes(), data)

    def test_cached_archive_rechecked_before_extraction(self):
        with TemporaryDirectory() as tmp, patch.object(native.subprocess, "run") as run:
            cached = Path(tmp) / "cache"
            cached.write_bytes(b"changed bytes")
            with patch.object(native, "archive_path", return_value=cached):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    native.extract_lean(Path(tmp), "4.0.0", "0" * 64, "fixture.tar.zst")
                run.assert_not_called()
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    native.bootstrap()
                self.assertEqual([call.args[0][0] for call in run.call_args_list], ["rustup"])

    def test_empty_cache_directory_is_not_an_installation(self):
        with TemporaryDirectory() as tmp, patch.object(native.subprocess, "run"):
            with patch.object(native, "archive_path", return_value=Path(tmp)):
                with self.assertRaisesRegex(ValueError, "regular archive"):
                    native.bootstrap()

    def test_failed_download_is_never_published(self):
        def provision(args, **kwargs):
            if args[0] == "curl":
                (Path(kwargs["cwd"]) / native.lean_pin()[2]).write_bytes(b"incomplete")

        with TemporaryDirectory() as tmp, patch.object(native.subprocess, "run", side_effect=provision):
            cached = Path(tmp) / "cache"
            with patch.object(native, "archive_path", return_value=cached):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    native.bootstrap()
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_source_only_toolchain_does_not_require_cargo(self):
        with TemporaryDirectory() as tmp, patch.object(native.shutil, "which", return_value="rustup"):
            rustc = Path(tmp) / "rustc"
            rustc.touch(mode=0o755)
            results = [f"1.0.0-{native.HOST}", str(rustc)]
            with patch.object(native.subprocess, "check_output", side_effect=results * 2), patch.object(
                    native.os, "access", return_value=True):
                self.assertEqual(native.rust_tools("1.0.0", compiler_only=True), rustc.parent)
                with self.assertRaisesRegex(ValueError, "Missing cargo"):
                    native.rust_tools("1.0.0")

    def test_missing_rust_does_not_trigger_install(self):
        with patch.object(native.shutil, "which", return_value="/bin/rustup"):
            with patch.object(native.subprocess, "check_output", return_value="stable") as lookup:
                with self.assertRaisesRegex(ValueError, "Missing"):
                    native.rust_tools("1.0.0")
                self.assertEqual(lookup.call_count, 1)
                self.assertEqual(lookup.call_args.kwargs["env"]["RUSTUP_AUTO_INSTALL"], "0")

    def test_reject_temporary_ancestor_config(self):
        with TemporaryDirectory() as tmp:
            config = Path(tmp) / ".cargo/config.toml"
            config.parent.mkdir()
            config.write_text("", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "Cargo configuration"):
                native.stage_sources(Path(tmp) / "work")


@unittest.skipUnless(os.name == "posix", "native subprocess checks need POSIX pipes")
class CommandTests(unittest.TestCase):
    def command(self, code, timeout=10):
        return native.run_tool([sys.executable, "-I", "-B", "-c", code],
                               env={}, cwd=ROOT, limit=4, timeout=timeout)

    def test_exact_limit(self):
        self.assertEqual(self.command("import os; os.write(1, b'1234')"), b"1234")

    def test_excess_output_is_stopped_before_exit(self):
        with self.assertRaisesRegex(ValueError, "exceeded"):
            self.command("import os, time; os.write(1, b'12345'); time.sleep(60)")

    def test_failed_writer_cannot_pass(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.command("import os; os.write(1, b'1234'); raise SystemExit(1)")

    def test_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.command("import time; time.sleep(60)", timeout=0.1)
