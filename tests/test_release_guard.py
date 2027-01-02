"""One pinned S4 comparison, independent of production admission or measurement."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_source_decision import SourceFixture  # noqa: E402
from examples.release_coverage import example, synthetic_outputs  # noqa: E402
from tools import evidence, native, platform_checks, release_coverage, release_guard as guard  # noqa: E402
from tools import repository, reproduction, trust, verification  # noqa: E402


class ReleaseGuard(SourceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.snapshot = self.replayed()
        self.paths = [self.root / name for name in ("plan", "observations", "outputs", "before", "after", "packet")]
        self.plan_path, self.observations, self.outputs, self.before, self.after, self.packet = self.paths
        self.packet.write_bytes(b"packet")
        for path in (self.before, self.after):
            path.write_bytes(evidence.canonical(self.snapshot))
        self.selected, self.data = example()
        self.pins = dict(revision="a"*40, inventory=self.selected["inventory"], source=native.ROOT / guard.SOURCE,
                         expect_r0_plan=verification._plan_id(self.plans), expect_packet=trust.digest(b"packet"))
        matrix = guard.configurations(self.pins["source"].read_bytes(), self.pins["inventory"],
                                      self.pins["expect_r0_plan"], self.pins["expect_packet"])
        for item, case in zip(self.selected["scopes"], matrix.values(), strict=True):
            old = release_coverage.scope_id(item["context"])
            item["context"].update(case["pins"], environment="b"*64, policy="c"*64)
            for row in self.data["rows"]:
                if row["scope"] != old:
                    continue
                row["scope"] = release_coverage.scope_id(item["context"])
                label = row["label"]
                if label in case["observations"]:
                    row["observation"] = case["observations"][label]
                    item["controls"][label]["result"] = trust.digest(row["observation"].encode("ascii"))
        self.pin()

    def pin(self):
        self.pins["expect_plan"] = self.data["plan"] = reproduction.fingerprint(self.selected)
        self.plan_path.write_bytes(evidence.canonical(self.selected))
        self.observations.write_bytes(evidence.canonical(self.data))
        self.outputs.write_bytes(evidence.canonical(synthetic_outputs(self.data)))

    def replayed(self):
        return dict(operation="replay", format=verification.FORMAT, plans=self.plans,
                    evaluations=self.complete(self.plans, b"packet", self.report))

    def inspect(self, **pins):
        return guard.inspect(*self.paths, **(self.pins | pins))

    def command(self, *extra):
        args = [sys.executable, "-I", "-B", native.ROOT / "tools/release_guard.py", *self.paths]
        for name, value in self.pins.items():
            args.extend(["--" + name.replace("_", "-"), value])
        return subprocess.run([*args, *extra], capture_output=True, timeout=15)

    def test_complete_snapshot_stays_inconclusive(self):
        with patch.object(native, "check", side_effect=AssertionError):
            report = self.inspect()
        self.assertEqual((report["ready"], report["qualification"]), (False, "INCONCLUSIVE"))
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["gates"], {gate: "pending" for gate in repository.RELEASE_GATES})
        coverage = report["coverage"]
        self.assertEqual((coverage["required"], coverage["supplied"], coverage["gaps"]), (56, 56, []))
        self.assertEqual(coverage["scopes"], [row["scope"] for row in report["platform"]])
        self.assertEqual(sorted((r["slots"], r["action"], r["withheld"]) for r in report["platform"]),
                         [(2, "simulate", False), (3, "simulate", True)])
        self.assertEqual(report["unrelated"]["gaps"], [])
        self.assertEqual(set(report["unrelated"]["first"]["entries"]), set(native.ENTRIES))
        self.assertNotIn("tools/release_guard.py", native.CONSUMER_INPUTS)

    def test_missing_gate_and_changed_withdrawal_cannot_pass_even_after_repinning(self):
        original = deepcopy(self.selected)
        for change in (lambda s: s["controls"].pop("Coverage"),
                       lambda s: s["controls"].update(Coverage="passed"),
                       lambda s: s["controls"]["Q20"].update(result="e"*64),
                       lambda s: s["controls"]["Q13"].update(result="e"*64),
                       lambda s: s["context"].update(checker="e"*64),
                       lambda s: s["context"].update(configuration="e"*64),
                       lambda s: s["context"].update(target="observe"),
                       lambda s: s["context"].update(environment="e"*64),
                       lambda s: s["context"].update(policy="e"*64)):
            self.selected = deepcopy(original)
            change(self.selected["scopes"][0])
            self.pin()
            with self.assertRaises(ValueError):
                self.inspect()
        self.selected = original
        self.selected["scopes"].pop()
        self.pin()
        with self.assertRaisesRegex(ValueError, "split platform"):
            self.inspect()

    def test_changed_result_for_larger_configuration_is_not_an_observation(self):
        original = platform_checks.corpus

        def changed(checker):
            details, batches = original(checker)
            trials, responses = batches[1]
            for row, pair in zip(trials["trials"], responses[1], strict=True):
                if row["request"]["launch"]["slots"] == 3 and row["current"]["available"] == 2:
                    pair[1] = pair[0]
            return details, batches
        with patch.object(platform_checks, "corpus", side_effect=changed), self.assertRaises(ValueError):
            self.inspect()

    def test_profiles_and_coverage_cannot_hide_missing_duplicate_or_changed_records(self):
        original = self.data["rows"]
        label = "Q20"
        match = [row for row in original if row["label"] == label]
        rest = [row for row in original if row["label"] != label]
        self.data["rows"] = rest + [match[0], match[0]]
        self.pin()
        report = self.inspect()
        self.assertEqual(sorted(row["reason"] for row in report["coverage"]["gaps"]), ["duplicate", "missing"])
        self.data["rows"] = rest + [dict(match[0], observation="observed"), match[1]]
        self.pin()
        self.assertEqual(self.inspect()["coverage"]["gaps"][0]["reason"], "mismatch")
        self.after.write_bytes(evidence.canonical(dict(self.snapshot, evaluations={})))
        with self.assertRaises(ValueError):
            self.inspect()
        duplicate = evidence.canonical(self.snapshot).replace(b'{"evaluations":', b'{"evaluations":{},"evaluations":')
        self.assertNotEqual(duplicate, self.before.read_bytes())
        self.after.write_bytes(duplicate)
        with self.assertRaises(ValueError):
            self.inspect()

    def test_unrelated_profile_change_is_reported_per_entry(self):
        with patch.object(self, "checker", "3"*64), patch.object(self, "plans", None):
            self.plans = self.plan()
            self.after.write_bytes(evidence.canonical(self.replayed()))
        result = self.inspect()
        for entry in native.ENTRIES:
            self.assertIn(dict(field="decision", entry=entry), result["unrelated"]["gaps"])
        self.assertFalse(result["ready"])

    def test_consumer_pins_and_changed_release_inventory_are_mandatory(self):
        for name, value in self.pins.items():
            bad = native.ROOT / "lean/F6.lean" if name == "source" else "e"*len(value)
            with self.subTest(field=name), self.assertRaises(ValueError):
                self.inspect(**{name: bad})
        read = trust.read_record

        def changed(path, limit, label):
            result = read(path, limit, label)
            if label == "release observations":
                self.plan_path.write_bytes(evidence.canonical(dict(self.selected, scopes=[])))
            return result
        with patch.object(trust, "read_record", side_effect=changed), self.assertRaisesRegex(ValueError, "changed plan"):
            self.inspect()

    def test_change_during_composition_invalidates_an_earlier_observation(self):
        compare = reproduction.compare_snapshots

        def changed(*args, **kwargs):
            report = compare(*args, **kwargs)
            self.observations.write_bytes(evidence.canonical(dict(self.data, rows=[])))
            return report

        with patch.object(reproduction, "compare_snapshots", side_effect=changed), self.assertRaisesRegex(
                ValueError, "changed release input"):
            self.inspect()

    def test_changed_procedure_outputs_during_composition(self):
        # The stable plan binding follows coverage and precedes the final
        # input recheck for both single-host and retained-output snapshots.
        bind = guard.bind

        def changed(*args, **kwargs):
            report = bind(*args, **kwargs)
            self.outputs.write_bytes(b"{}\n")
            return report

        with patch.object(guard, "bind", side_effect=changed), self.assertRaisesRegex(
                ValueError, "changed release input"):
            self.inspect()
        bad = self.command()
        self.assertEqual((bad.returncode, bad.stdout), (2, b""))

    def test_cli_uses_real_repository_source_and_rejects_bad_record(self):
        good = self.command()
        self.assertEqual(good.returncode, 5, good.stderr)
        self.assertEqual(json.loads(good.stdout), self.inspect())
        self.assertEqual(good.stdout, evidence.canonical(self.inspect()))
        alias = self.root / "source-link"
        alias.symlink_to(self.pins["source"])
        for bad in (alias, native.ROOT / "lean/F6.lean"):
            with patch.dict(self.pins, source=bad):
                result = self.command()
                self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertEqual(self.command("--revision", self.pins["revision"]).returncode, 2)
        for bad in (b"{}\n", b"x"*(evidence.MAX_RECORD+1), b"["*5000 + b"]"*5000 + b"\n"):
            self.plan_path.write_bytes(bad)
            result = self.command()
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            self.assertNotIn(b"Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
