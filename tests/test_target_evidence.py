"""Diagnose independent F6 target observations without trusting reported agreement."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import f6, target_evidence as target, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402

REVISION = "1" * 40


def corpus():
    """Independent arithmetic fixture, including raw AL on fault and saved BL."""
    data = bytearray()
    for entry in ("add", "sub", "wrap"):
        for x in range(256):
            for y in range(256):
                result = x - y if entry == "sub" else x + y
                status = 2 if result < 0 else int(entry == "add" and result > 255)
                data.extend((result % 256, status, 37))
    return bytes(data)


class TargetEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = corpus()
        cls.scope, cls.images = target.plan(REVISION)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def side(self, run, kind="physical", *, data=None, **changes):
        path, stream = self.root / (run + ".json"), self.root / (run + ".bin")
        raw = self.data if data is None else data
        stream.write_bytes(raw)
        record = dict(self.scope, format=target.FORMAT, run=run * 64, target=trust.digest(run.encode()),
                      runtime="linux-test", result=sha256(raw).hexdigest())
        path.write_bytes(canonical(record | changes))
        return [path, sha256(path.read_bytes()).hexdigest(), kind, trust.digest(("site" + run).encode()), stream]

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/target_evidence.py"), *args],
                              capture_output=True, timeout=15)

    def test_cli_binds_real_repository_workload_and_rejects_bad_record(self):
        result = self.cli("scope", REVISION)
        self.assertEqual((result.returncode, result.stdout), (0, canonical(self.scope)))
        inputs = f6.checker_inputs(ROOT)
        self.assertEqual(inputs["lean/F6.lean"], (ROOT / "lean/F6.lean").read_bytes())
        self.assertIn("lean/F6Corpus.lean", inputs)
        first, repeat = self.side("a"), self.side("b")
        result = self.cli("compare", REVISION, *first, *repeat)
        self.assertEqual(result.returncode, 5)
        report = json.loads(result.stdout)
        self.assertTrue(report["match"])
        self.assertFalse(report["gaps"])
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["qualification"], "INCONCLUSIVE")
        self.assertFalse(report["hardware_authenticated"] or report["portability_established"])
        self.assertEqual(report["scope"], self.scope)
        repeat[0].write_bytes(b"{}\n")
        for args in ((*first, *repeat), (*first, *repeat[:-1])):
            bad = self.cli("compare", REVISION, *args)
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
            self.assertNotIn(b"Traceback", bad.stderr)

    def test_matching_records_require_independent_targets_hosts_and_runs(self):
        first, repeat = self.side("a"), self.side("b")
        for other in (first, [*repeat[:3], first[3], repeat[4]],
                      self.side("c", target=trust.digest(b"a"))):
            with self.assertRaisesRegex(ValueError, "identities are not independent"):
                target.compare(REVISION, first, other)
        record = json.loads(repeat[0].read_bytes())
        repeat[0].write_bytes(canonical(dict(record, run="a" * 64)))
        repeat[1] = trust.digest(repeat[0].read_bytes())
        with self.assertRaisesRegex(ValueError, "identities are not independent"):
            target.compare(REVISION, first, repeat)
        for revision in ("main", "0" * 40, "a" * 10, True):
            with self.assertRaisesRegex(ValueError, "invalid revision identity"):
                target.compare(revision, first)

    def test_changed_pins_and_result_are_visible(self):
        old = {field: "9" * len(value) for field, value in self.scope.items()}
        damaged = self.data[:-1] + b"\0"
        report = target.compare(REVISION, self.side("a"), self.side("b", "simulation", runtime="emu",
                                                                   data=damaged, **old))
        self.assertFalse(report["match"])
        for field in (*self.scope, "physical_unconfirmed"):
            self.assertIn(dict(side="repeat", field=field), report["gaps"])
        self.assertIn(dict(field="runtime"), report["gaps"])
        self.assertEqual(report["observations"]["repeat"]["reported_kind"], "simulation")
        self.assertEqual(report["observations"]["repeat"]["runtime"], "emu")
        fault = dict(entry="wrap", x=255, y=255, lane="bl", first=37, second=0)
        self.assertIn(dict(field="result", difference=fault), report["gaps"])
        self.assertIn(dict(side="repeat", field="oracle", difference=fault), report["gaps"])

    def test_identical_wrong_results_do_not_mask_a_missing_borrow(self):
        offset = (65536 + 1) * 3 + 1
        wrong = self.data[:offset] + b"\0" + self.data[offset+1:]
        report = target.compare(REVISION, self.side("a", data=wrong), self.side("b", data=wrong))
        self.assertFalse(report["match"])
        fault = dict(entry="sub", x=0, y=1, lane="dl", first=2, second=0)
        self.assertEqual(report["gaps"], [dict(side=s, field="oracle", difference=fault)
                                          for s in ("first", "repeat")])

    def test_absence_and_unconfirmed_collection_remain_gaps(self):
        report = target.compare(REVISION, self.side("a", "unverified"))
        self.assertFalse(report["match"])
        self.assertEqual(report["gaps"], [dict(side="first", field="physical_unconfirmed"),
                                          dict(field="repeat_unavailable")])

    def test_consumer_pins_and_strict_file_and_scope_limits(self):
        first = self.side("a")
        for slot, bad in ((1, "f" * 64), (2, "virtual"), (3, "site"), (4, first[0])):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                target.read([*first[:slot], bad, *first[slot+1:]])
        for bad in (self.data[:-1], self.data + b"\0", self.data[::-1]):
            first[4].write_bytes(bad)
            with self.assertRaisesRegex(ValueError, "wrong F6 stream"):
                target.read(first)
        for change in (dict(runtime=" "), dict(runtime="a" * 129), dict(runtime=True), dict(extra=False),
                       dict(artifact="abc"), dict(host="a" * 64), dict(format="other"), dict(result=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                target.read(self.side("b", **change))
        for raw in (b" " * target.LIMIT + b"\n", b'{"a":1,"a":2}\n', b"[" * 1500 + b"]" * 1500 + b"\n",
                    b"\xff\n", first[0].read_bytes() + b"\n"):
            first[0].write_bytes(raw)
            first[1] = trust.digest(raw)
            with self.assertRaises(ValueError):
                target.read(first)

    def test_redirected_files_are_rejected(self):
        for slot in (0, 4):
            first = self.side("a")
            link = self.root / ("link" + str(slot))
            link.symlink_to(first[slot])
            first[slot] = link
            with self.assertRaises(ValueError):
                target.read(first)

    def test_scope_is_rechecked_after_comparison(self):
        plans = [(self.scope, self.images), (dict(self.scope, workload="c" * 64), self.images)]
        with patch.object(target, "plan", side_effect=plans), self.assertRaisesRegex(ValueError, "scope changed"):
            target.compare(REVISION, self.side("a"))

    def campaign_side(self, run, host, kind="physical", *, data=None, toolchain="9"*64, **changes):
        path, stream = self.root / (run + "-campaign.json"), self.root / (run + "-campaign.bin")
        raw = self.data if data is None else data
        stream.write_bytes(raw)
        record = dict(self.scope, format=target.CAMPAIGN_FORMAT, run=run * 64,
                      target=trust.digest(run.encode()), runtime="linux-test", host=host * 64, toolchain=toolchain,
                      source=trust.digest(("source"+run).encode()), platform="x86_64", kind=kind,
                      configuration="lab-1", kernel="linux-test",
                      result=sha256(raw).hexdigest())
        path.write_bytes(canonical(record | changes))
        return [path, sha256(path.read_bytes()).hexdigest(), kind,
                trust.digest(("site" + run).encode()), stream]

    def test_campaign_binds_two_hosts_and_one_toolchain(self):
        first, repeat = self.campaign_side("a", "a"), self.campaign_side("b", "b")
        report = target.compare_campaign(REVISION, first, repeat)
        self.assertTrue(report["match"])
        self.assertEqual(report["format"], target.CAMPAIGN_FORMAT)
        self.assertFalse(report["hardware_authenticated"])
        same_host = self.campaign_side("c", "a")
        with self.assertRaisesRegex(ValueError, "not independent"):
            target.compare_campaign(REVISION, first, same_host)
        different_toolchain = self.campaign_side("d", "c", toolchain="a"*64)
        report = target.compare_campaign(REVISION, first, different_toolchain)
        self.assertFalse(report["match"])
        self.assertIn({"field": "toolchain"}, report["gaps"])
        simulation = self.campaign_side("e", "d", kind="simulation")
        report = target.compare_campaign(REVISION, first, simulation)
        self.assertIn({"side": "repeat", "field": "physical_unconfirmed"}, report["gaps"])

    def test_campaign_rejects_v1_or_missing_provenance(self):
        first, repeat = self.campaign_side("a", "a"), self.campaign_side("b", "b")
        record = json.loads(first[0].read_bytes())
        first[0].write_bytes(canonical(dict(record, format=target.FORMAT)))
        first[1] = sha256(first[0].read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "invalid F6 campaign"):
            target.compare_campaign(REVISION, first, repeat)

    def references(self):
        return tuple(target.source_reference(REVISION, trust.digest(("source"+run).encode()),
                                             trust.digest(("site"+run).encode())) for run in ("a", "b"))

    def test_campaign_source_must_match_the_checked_repository_inputs(self):
        first, repeat = self.campaign_side("a", "c"), self.campaign_side("b", "d")
        refs = self.references()
        original = json.loads(repeat[0].read_bytes())
        with patch.object(target, "_stream", side_effect=AssertionError("premature stream read")):
            for field in ("source", "revision", "artifact", "workload", "contract"):
                replacement = "7"*40 if field == "revision" else trust.digest(b"other source")
                data = canonical(original | {field: replacement})
                repeat[0].write_bytes(data)
                repeat[1] = trust.digest(data)
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "not bound"):
                    target.compare_bound_campaign(REVISION, first, repeat, refs)
            repeat = self.campaign_side("b", "d")
            for bad in (None, (), refs[:1], refs*2, refs[::-1], refs[:1]*2, (refs[0], "0"*64),
                        (refs[0], True), (refs[0], "X"*64), (refs[0], trust.digest(b"other"))):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    target.compare_bound_campaign(REVISION, first, repeat, bad)
            repeat[3] = trust.digest(b"wrong site")
            with self.assertRaisesRegex(ValueError, "not bound"):
                target.compare_bound_campaign(REVISION, first, repeat, refs)

    def test_bound_cli_preserves_legacy_scope_and_independent_capture_ids(self):
        self.assertEqual(set(self.scope), {"revision", "workload", "artifact", "contract"})
        first, repeat = self.campaign_side("a", "c"), self.campaign_side("b", "d")
        refs = self.references()
        for key, pin, side in zip(("a", "b"), refs, (first, repeat), strict=True):
            source = trust.digest(("source"+key).encode())
            result = self.cli("source-reference", REVISION, source, side[3])
            expected = dict(format="linura-verify.f6-source-reference/v1", scope=self.scope,
                            site=side[3], source=source)
            self.assertEqual((result.returncode, result.stdout), (0, (pin+"\n").encode()))
            self.assertEqual(pin, sha256(canonical(expected)).hexdigest())
        result = self.cli("campaign-bound", REVISION, *refs, *first, *repeat)
        self.assertEqual(result.returncode, 5)
        report = json.loads(result.stdout)
        self.assertEqual(report["format"], "linura-verify.f6-bound-comparison/v1")
        self.assertEqual(report["source_references"], dict(first=refs[0], repeat=refs[1]))
        self.assertTrue(report["match"] and report["diagnostic_only"])
        self.assertFalse(report["hardware_authenticated"] or report["portability_established"])
        self.assertEqual(report["qualification"], "INCONCLUSIVE")
        for pins in ((), refs[:1], refs[::-1]):
            result = self.cli("campaign-bound", REVISION, *pins, *first, *repeat)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
        raw = canonical(json.loads(repeat[0].read_bytes()) | {"source": trust.digest(b"unrelated")})
        repeat[0].write_bytes(raw)
        repeat[1] = trust.digest(raw)
        self.assertTrue(target.compare_campaign(REVISION, first, repeat)["match"])
        bad = self.cli("campaign-bound", REVISION, *refs, *first, *repeat)
        self.assertEqual((bad.returncode, bad.stdout), (2, b""))

    def test_bound_inputs_are_rechecked_and_the_oracle_remains_mandatory(self):
        data = self.data[:-1] + b"\x00"
        first = self.campaign_side("a", "c", data=data)
        repeat = self.campaign_side("b", "d", kind="simulation", data=data, toolchain="5"*64)
        refs = self.references()
        report = target.compare_bound_campaign(REVISION, first, repeat, refs)
        self.assertFalse(report["match"])
        self.assertEqual([x["field"] for x in report["gaps"]],
                         ["toolchain", "oracle", "physical_unconfirmed", "oracle"])
        inputs = f6.checker_inputs(ROOT)
        altered = inputs | {"lean/F6.lean": inputs["lean/F6.lean"] + b"\n"}
        with patch.object(f6, "checker_inputs", return_value=altered), \
                patch.object(target, "_stream", side_effect=AssertionError("premature read")), \
                self.assertRaisesRegex(ValueError, "not bound"):
            target.compare_bound_campaign(REVISION, first, repeat, refs)
        with patch.object(f6, "checker_inputs", side_effect=[inputs, altered]), \
                self.assertRaisesRegex(ValueError, "scope changed"):
            target.compare_bound_campaign(REVISION, first, repeat, refs)

    def test_campaign_requires_nonzero_digests_and_detects_conflicting_labels(self):
        for field in ("run", "source", "target", "toolchain", "host", "result"):
            for value in ("0" * 64, "9" * 40, "g" * 64, True):
                side = self.campaign_side("a", "a")
                record = json.loads(side[0].read_bytes())
                side[0].write_bytes(canonical(record | {field: value}))
                side[1] = trust.digest(side[0].read_bytes())
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    target.read_campaign(side)
        for key in ("runtime", "platform", "kernel", "configuration"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "simulator"):
                target.read_campaign(self.campaign_side("a", "a", **{key: "x86-QEMU8"}))
        for key in ("host", "toolchain", "source", "kind"):
            side = self.campaign_side("a", "a")
            record = json.loads(side[0].read_bytes())
            del record[key]
            side[0].write_bytes(canonical(record))
            side[1] = trust.digest(side[0].read_bytes())
            with self.assertRaises(ValueError):
                target.read_campaign(side)

    def test_campaign_requires_independent_files_and_each_identity(self):
        first = self.campaign_side("a", "c")
        record = target.read_campaign(first)[0]
        for field in ("run", "target", "source", "host", "site"):
            second = self.campaign_side("b", "d")
            if field == "site":
                second[3] = first[3]
            else:
                changed = json.loads(second[0].read_bytes()) | {field: record[field]}
                second[0].write_bytes(canonical(changed))
                second[1] = trust.digest(second[0].read_bytes())
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "not independent"):
                target.compare_campaign(REVISION, first, second)
        second = self.campaign_side("b", "d")
        linked = self.root / "hardlink"
        linked.hardlink_to(first[4])
        for path in (linked, first[4]):
            with self.assertRaisesRegex(ValueError, "reuses one stream"):
                target.compare_campaign(REVISION, first, [*second[:-1], path])
        with self.assertRaises(ValueError):
            target.compare_campaign(REVISION, first, None)

    def test_campaign_mixed_scopes_and_shared_oracle_fault(self):
        damaged = self.data[:-1] + b"\0"
        first = self.campaign_side("a", "c", data=damaged)
        second = self.campaign_side("b", "d", kind="simulation", data=damaged,
                                    revision="e"*40, platform="other", kernel="other", runtime="other",
                                    configuration="other", workload="f"*64)
        second[2] = "physical"
        report = target.compare_campaign(REVISION, first, second)
        self.assertFalse(report["match"])
        self.assertEqual({gap["field"] for gap in report["gaps"]},
                         {"platform", "kernel", "configuration", "runtime", "revision", "workload",
                          "classification", "physical_unconfirmed", "oracle"})
        fault = dict(entry="wrap", x=255, y=255, lane="bl", first=37, second=0)
        for side in ("first", "repeat"):
            self.assertIn(dict(side=side, field="oracle", difference=fault), report["gaps"])

    def test_campaign_real_cli_and_closed_record_versions(self):
        first, second = self.campaign_side("a", "c"), self.campaign_side("b", "d")
        result = self.cli("campaign", REVISION, *first, *second)
        self.assertEqual(result.returncode, 5)
        report = json.loads(result.stdout)
        self.assertTrue(report["match"] and report["diagnostic_only"])
        self.assertFalse(report["hardware_authenticated"] or report["portability_established"])
        self.assertEqual(report["qualification"], "INCONCLUSIVE")
        with self.assertRaises(ValueError):
            target.read(first)
        with self.assertRaises(ValueError):
            target.read_campaign(self.side("e"))
        second[4].write_bytes(self.data[:-1])
        for args in ((*first, *second), (*first, *second[:-1])):
            failure = self.cli("campaign", REVISION, *args)
            self.assertEqual((failure.returncode, failure.stdout), (2, b""))
            self.assertNotIn(b"Traceback", failure.stderr)


if __name__ == "__main__":
    unittest.main()
