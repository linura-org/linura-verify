"""Adversarial tests for real offline workload records."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, duplicate_builds, native, real_workload  # noqa: E402


class RealWorkload(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        for path in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "lean-toolchain",
                     "ARCHITECTURE.md", "ROADMAP.md", "docs/qualification.md"):
            (self.root / path).parent.mkdir(exist_ok=True)
            (self.root / path).write_text(path)
        for folder, suffix in (("contracts", ".json"), ("lean", ".lean"),
                               ("crates", ".rs"), ("profiles", ".rs"), ("tools", ".py")):
            directory = self.root / folder
            directory.mkdir()
            (directory / ("input" + suffix)).write_text(folder)
        lean, digest, _ = native.lean_pin()
        packet, plan = "a" * 64, "b" * 64
        self.record = {
            "format": "linura-verify.benchmark/v1",
            "run": 1,
            "environment": dict(workload=benchmark.workload(self.root), lean=lean, lean_archive=digest,
                                rust=native.rust_pin(), suite_workers=3, available_cpus=4),
            "max_process_rss_kib": 123,
            "measurements": [
                {"phase": "suite", "outcome": "completed", "cpu_ns": 90,
                 "wall_ns": 120, "details": {"scope": "real"}},
                {"phase": "r0.cold", "outcome": "completed", "cpu_ns": 30,
                 "wall_ns": 40, "details": dict(packet=packet, plan=plan, proof_bytes=123)},
            ],
        }
        def append(name, **details):
            self.record["measurements"].append(dict(phase=name, outcome="completed", cpu_ns=1,
                                                     wall_ns=1, details=details))

        append("m0.cold", packet=packet, proof_bytes=123)
        append("r0.plan", plan=plan)
        append("r0.direct_store", plan=plan, packet=packet, proof_bytes=123)
        all_roots = ["M0", "credit", "remaining"]
        choices = {"baseline": all_roots, "private": ["remaining"], "shared": all_roots[1:],
                   "redirect": ["credit"], "remove": ["remaining"], "missing_index": all_roots,
                   "incomplete_index": all_roots, "unchanged": [], "shared_context": all_roots[1:],
                   "denial_lifted": all_roots}
        for label, selected in choices.items():
            trial = "q14." + label
            append(trial, plans=plan, packet=packet, facts=12, edges=12, control="agreement", workers=2,
                   calls=[selected.copy(), all_roots.copy()])
            append(trial + ".selective", plans=plan, selected=selected.copy(),
                   reused=sorted(set(all_roots) - set(selected)))
            append(trial + ".full", plans=plan, selected=all_roots.copy(), reused=[])
        for label, control, calls in (("interrupted", "interrupted", [["M0"]]),
                                      ("revoked", "REVOKED", []), ("restore_bytes", "REVOKED", []),
                                      ("false_result", "UNPROVED_CLAUSE", [["remaining"], all_roots])):
            append("q14." + label, plans=plan, packet=packet, facts=12, edges=12, control=control, calls=calls, workers=1)
        # Isolate the workload checks from unrelated I1 fixtures, retaining
        # real row validation. Exercise the complete I1 gate separately below.
        def historical(record, *, live):
            self.assertIs(live, False)
            return benchmark.summarize([record])

        self.validate = benchmark.validate_run
        for context in (patch.object(benchmark, "ROOT", self.root),
                        patch.object(benchmark, "validate_run", side_effect=historical)):
            context.start()
            self.addCleanup(context.stop)

    def test_full_inventory_retains_the_original_digest_and_limits(self):
        from hashlib import sha256

        # Include the five existing inputs and exercise both sides of the
        # original ceiling as well as the new ceiling. A truncated prefix
        # must never be treated as the complete workload.
        paths = sorted(p for p in self.root.rglob("*")
                       if p.parent.name in {"contracts", "lean", "crates", "profiles", "tools"})
        self.assertEqual(len(paths), 5)
        for size in (512, 513, 1024):
            for i in range(len(paths), size):
                path = self.root / "tools" / f"part-{i:04d}.py"
                path.write_bytes(str(i).encode("ascii"))
                paths.append(path)
            expected = sha256()
            for path in sorted(paths):
                name = path.relative_to(self.root).as_posix().encode()
                data = path.read_bytes()
                expected.update(len(name).to_bytes(4, "big") + name + len(data).to_bytes(8, "big") + data)
            self.assertEqual(real_workload.fingerprint(self.root), (expected.hexdigest(), size))
        prior, _ = real_workload.fingerprint(self.root)
        paths[-1].write_bytes(b"changed")
        self.assertNotEqual(real_workload.fingerprint(self.root)[0], prior)
        (self.root / "tools" / "overflow.py").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "invalid real-workload input"):
            real_workload.fingerprint(self.root)

    def test_byte_budget_still_applies_across_the_whole_inventory(self):
        self.assertEqual(real_workload.MAX_BYTES, 64 * 1024 * 1024)
        total = sum(len(name) for name in ("contracts", "lean", "crates", "profiles", "tools"))
        with patch.object(real_workload, "MAX_BYTES", total):
            self.assertEqual(real_workload.fingerprint(self.root)[1], 5)
            (self.root / "tools" / "extra.py").write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "oversized"):
                real_workload.fingerprint(self.root)

    def test_summary_binds_inputs_and_resources(self):
        result = real_workload.summarize(self.record, self.root)
        self.assertEqual(result["workload_kind"], "real")
        self.assertEqual(result["input_count"], 5)
        self.assertEqual(result["resources"]["cpu_ns"], 90)
        self.assertEqual(result["resources"]["wall_ns"], 120)
        self.assertEqual(result["resources"]["peak_process_rss_kib"], 123)
        self.assertEqual(result["environment"], self.record["environment"])
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["run"], 1)
        for row in self.record["measurements"]:
            phase = result["phases"][row["phase"]]
            self.assertEqual(json.loads(phase["details"]), row["details"])
            self.assertEqual((phase["wall_ns"], phase["cpu_ns"]), (row["wall_ns"], row["cpu_ns"]))

    def test_incomplete_i1_inventory_cannot_pass_even_with_good_pairs(self):
        with patch.object(benchmark, "validate_run", self.validate), self.assertRaisesRegex(ValueError, "baseline"):
            real_workload.summarize(self.record, self.root)

    def test_missing_cold_or_selective_phase_is_rejected(self):
        for name in ("r0.cold", "q14.shared.selective", "q14.shared.full", "q14.shared",
                     "q14.remove.full", "q14.unchanged.selective"):
            record = json.loads(json.dumps(self.record))
            record["measurements"] = [row for row in record["measurements"]
                                     if row["phase"] != name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                real_workload.summarize(record, self.root)

    def test_serial_controls_and_paired_workers_match_recorded_capacity(self):
        for label in (*real_workload.CONTROLS, *real_workload.SELECTED):
            record = deepcopy(self.record)
            trial = next(row["details"] for row in record["measurements"] if row["phase"] == "q14." + label)
            old = trial.pop("workers")
            for workers in (None, True, 0, 3 - old, 3):
                if workers is not None:
                    trial["workers"] = workers
                with self.subTest(label=label, workers=workers), self.assertRaisesRegex(ValueError, "worker count"):
                    real_workload.summarize(record, self.root)
        for slots in (True, 0, 4, None):
            host = self.record["environment"] | {"suite_workers": slots, "available_cpus": 3}
            with self.subTest(slots=slots), self.assertRaisesRegex(ValueError, "worker capacity"):
                real_workload.summarize(dict(self.record, environment=host), self.root)
        self.record["environment"]["suite_workers"] = 1
        for row in self.record["measurements"]:
            if "workers" in row["details"]:
                row["details"]["workers"] = 1
        real_workload.summarize(self.record, self.root)

    def test_controls_require_exact_reason_and_kernel_calls(self):
        for label, wrong_calls in (("interrupted", []), ("revoked", [["M0"]]),
                                   ("restore_bytes", [["remaining"]]), ("false_result", [["remaining"]])):
            name = "q14." + label
            for change in (None, dict(control="agreement"), dict(calls=wrong_calls), dict(packet="c" * 64)):
                record = deepcopy(self.record)
                rows = record["measurements"]
                trial = next(row for row in rows if row["phase"] == name)
                if change is None:
                    rows.remove(trial)
                else:
                    trial["details"].update(change)
                with self.subTest(label=label, change=change), self.assertRaises(ValueError):
                    real_workload.summarize(record, self.root)
        for suffix in (".selective", ".full"):
            record = deepcopy(self.record)
            row = next(r for r in record["measurements"] if r["phase"] == "q14.baseline" + suffix)
            record["measurements"].append(dict(row, phase="q14.revoked" + suffix))
            with self.assertRaises(ValueError):
                real_workload.summarize(record, self.root)

    def test_repeated_requests_bind_trial_and_both_callbacks(self):
        for label in ("interrupted", "missing_index", "incomplete_index", "unchanged",
                      "revoked", "restore_bytes", "denial_lifted"):
            record = deepcopy(self.record)
            trial = "q14." + label
            for row in record["measurements"]:
                if row["phase"] in (trial, trial + ".selective", trial + ".full"):
                    row["details"]["plans"] = "f" * 64
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "inconsistent scope"):
                real_workload.summarize(record, self.root)
        for key in ("facts", "edges"):
            record = deepcopy(self.record)
            row = next(r for r in record["measurements"] if r["phase"] == "q14.unchanged")
            row["details"][key] += 1
            with self.assertRaisesRegex(ValueError, "inconsistent scope"):
                real_workload.summarize(record, self.root)

    def test_failures_duplicates_and_invalid_resources_are_rejected(self):
        for change in (
            {"outcome": "timeout"},
            {"phase": "suite"},
            {"cpu_ns": True},
            {"wall_ns": -1},
            {"details": None},
        ):
            record = json.loads(json.dumps(self.record))
            record["measurements"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                real_workload.summarize(record, self.root)
        for key in ("run", "max_process_rss_kib"):
            for value in (True, 0, -1):
                with self.assertRaises(ValueError):
                    real_workload.summarize(dict(self.record, **{key: value}), self.root)

    def test_invalid_or_inconsistent_replay_scope(self):
        for name, changes in (
            ("m0.cold", dict(packet="d" * 64)), ("r0.cold", dict(plan="p")),
            ("r0.cold", dict(proof_bytes=True)), ("r0.cold", dict(proof_bytes=124)),
            ("q14.shared", dict(packet="e" * 64)), ("q14.shared", dict(control="REVOKED")),
            ("q14.shared", dict(calls=[])), ("q14.shared", dict(facts=True)),
            ("q14.shared.selective", dict(selected=["credit"])),
            ("q14.shared.selective", dict(reused=["remaining"])),
            ("q14.shared.full", dict(reused=["M0"])), ("q14.shared.full", dict(plans="d" * 64)),
        ):
            record = deepcopy(self.record)
            rows = {r["phase"]: r for r in record["measurements"]}
            rows[name]["details"].update(changes)
            with self.subTest(name=name, changes=changes), self.assertRaises(ValueError):
                real_workload.summarize(record, self.root)
        trial = deepcopy(self.record)
        for row in trial["measurements"]:
            if row["phase"] == "q14.shared.selective":
                row["phase"] = "q14.arbitrary"
        with self.assertRaises(ValueError):
            real_workload.summarize(trial, self.root)

    def test_matching_partial_replay_pairs_cannot_hide_missing_callbacks(self):
        record = deepcopy(self.record)
        host = dict(self.record["environment"], workspace="fresh", parallel_runs=1)
        record["environment"] = host
        record["measurements"][0]["details"] = dict(diagnostic_build="compiled")
        with patch.object(benchmark, "environment", return_value=host):
            result = duplicate_builds.pair(record, dict(record, run=2))
            self.assertEqual(result["phases"]["suite"]["cpu_delta_ns"], 0)
            rows = record["measurements"]
            revoked = next(row["details"] for row in rows if row["phase"] == "q14.revoked")
            revoked["workers"] = 2
            with self.assertRaisesRegex(ValueError, "worker count"):
                duplicate_builds.pair(record, dict(record, run=2))
            revoked["workers"] = 1
            rows[:] = [row for row in rows if row["phase"] != "q14.private.full"]
            with self.assertRaisesRegex(ValueError, "inconsistent q14.private full"):
                duplicate_builds.pair(record, dict(record, run=2))

    def test_independent_workload_pins(self):
        for field in ("workload", "rust", "lean", "lean_archive"):
            wrong = self.record["environment"] | {field: "c" * 64}
            with self.subTest(field=field), self.assertRaises(ValueError):
                real_workload.summarize(dict(self.record, environment=wrong), self.root)
        (self.root / "Cargo.lock").write_text("different")
        with self.assertRaisesRegex(ValueError, "workload changed"):
            real_workload.summarize(self.record, self.root)

    def test_input_changes_and_redirected_inputs_are_detected(self):
        before = real_workload.summarize(self.record, self.root)["source_fingerprint"]
        (self.root / "crates" / "input.rs").write_text("changed")
        with self.assertRaisesRegex(ValueError, "workload changed"):
            real_workload.summarize(self.record, self.root)
        self.record["environment"]["workload"] = benchmark.workload(self.root)
        after = real_workload.summarize(self.record, self.root)["source_fingerprint"]
        self.assertNotEqual(before, after)
        with patch.object(real_workload, "MAX_BYTES", 4), self.assertRaisesRegex(ValueError, "oversized"):
            real_workload.summarize(self.record, self.root)

    @unittest.skipUnless(os.name == "posix", "requires links and FIFOs")
    def test_reject_redirects_and_special_files(self):
        (self.root / "crates" / "redirect.rs").symlink_to(self.root / "contracts" / "input.json")
        with self.assertRaisesRegex(ValueError, "redirected"):
            real_workload.summarize(self.record, self.root)
        sample = self.root / "sample"
        sample.symlink_to(self.root / "Cargo.toml")
        with self.assertRaisesRegex(ValueError, "regular"):
            real_workload.main([sample, self.root])
        sample.unlink()
        os.mkfifo(sample)
        with self.assertRaisesRegex(ValueError, "regular"):
            real_workload.main([sample, self.root])

    def test_cli_round_trip_bounded_duplicate_free_input(self):
        sample = self.root / "sample"
        raw = json.dumps(self.record).encode()
        sample.write_bytes(raw)
        output = StringIO()
        with redirect_stdout(output):
            report = real_workload.main([sample, self.root])
        self.assertEqual(json.loads(output.getvalue().removeprefix("real-workload ")), report)
        for invalid in (raw[:-1] + b', "run": 1}', raw.replace(b'"facts":', b'"facts":12, "facts":', 1),
                        raw + b' ' * real_workload.MAX_SAMPLE, b"[" * 33 + b"]" * 33):
            sample.write_bytes(invalid)
            with self.assertRaises(ValueError):
                real_workload.main([sample, self.root])


if __name__ == "__main__":
    unittest.main()
