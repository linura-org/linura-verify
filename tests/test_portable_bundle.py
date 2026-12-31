"""Adversarial tests for portable bundle evolution controls."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_source_decision import SourceFixture  # noqa: E402
from tools import evidence, portable_bundle as portable, portable_checks, verification  # noqa: E402
from tools.portable_bundle import (  # noqa: E402
    body_digest, decode, encode, migrate, replay_required,
)


class PortableBundleTests(unittest.TestCase):
    def setUp(self):
        self.body = {"claims": ["D", "F"], "target": "credit"}
        self.v1 = encode(self.body)

    def test_round_trip_is_canonical(self):
        self.assertEqual(decode(self.v1)["body"], self.body)
        self.assertFalse(replay_required(self.v1, self.v1))

    def test_unknown_critical_extension_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown critical"):
            encode(self.body, extensions=[{
                "name": "x-future", "critical": True, "value": "required",
            }])

    def test_noncritical_extension_survives_migration(self):
        ext = [{"name": "x-note", "critical": False, "value": "preserve"}]
        migrated = migrate(encode(self.body, extensions=ext))
        result = decode(migrated)
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["extensions"], ext)
        self.assertTrue(result["migration"]["replay_required"])
        self.assertTrue(replay_required(self.v1, migrated))
        self.assertEqual(body_digest(self.v1), body_digest(migrated))

    def test_migration_cannot_change_body_identity(self):
        migrated = migrate(self.v1)
        self.assertEqual(body_digest(self.v1), body_digest(migrated))

    def test_unknown_top_level_field_is_invalid(self):
        with self.assertRaises(ValueError):
            decode(b'{"body":{},"extensions":[],"format":"linura-verify.portable-bundle/v1",'
                   b'"revision":1,"surprise":true}\n')

    def test_stale_migration_is_invalid(self):
        with self.assertRaisesRegex(ValueError, "unsupported migration"):
            encode(self.body, revision=2, migration={
                "from": 1, "to": 2, "replay_required": False,
            })

    def test_reordered_or_duplicate_extensions_are_invalid(self):
        extensions = [
            {"name": "x-a", "critical": False, "value": 1},
            {"name": "x-a", "critical": False, "value": 2},
        ]
        with self.assertRaisesRegex(ValueError, "unordered or duplicate"):
            encode(self.body, extensions=extensions)

    def test_truncated_and_noncanonical_bytes_are_invalid(self):
        with self.assertRaises(ValueError):
            decode(self.v1[:-1])
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            decode(b'{"format":"linura-verify.portable-bundle/v1","revision":1,'
                   b'"body":{},"extensions":[]}\n'.replace(b'"body":{}', b'"body": { }'))

    def test_strict_revision_selection_cannot_enable_a_future_reader(self):
        for supported in ((), (True,), (1.0,), (3,), (1, 3), (1, 1), "1", None, ([1],)):
            with self.subTest(supported=supported), self.assertRaises(ValueError):
                decode(self.v1, supported=supported)
        for version in (True, 1.0, False, 0, 3, "1"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                decode(evidence.canonical(dict(decode(self.v1), revision=version)), supported=(1, 2))
        with self.assertRaises(ValueError):
            decode(evidence.canonical(dict(decode(self.v1), revision=3)), supported=(3,))
        with self.assertRaises(ValueError):
            decode(migrate(self.v1), supported=(1,))
        with self.assertRaises(ValueError):
            migrate(migrate(self.v1))
        with self.assertRaises(ValueError):
            migrate(self.v1, target_revision=2.0)

    def test_migration_fields_cannot_substitute_boolean_or_number(self):
        valid = decode(migrate(self.v1))
        for key, wrong in (("from", True), ("from", 1.0), ("to", 2.0), ("replay_required", 1),
                           ("replay_required", "true"), ("replay_required", None)):
            altered = dict(valid["migration"], **{key: wrong})
            with self.subTest(key=key, wrong=wrong), self.assertRaises(ValueError):
                encode(self.body, revision=2, migration=altered)
            with self.assertRaises(ValueError):
                decode(evidence.canonical(dict(valid, migration=altered)))
        with self.assertRaises(ValueError):
            encode(self.body, migration=valid["migration"])
        with self.assertRaises(ValueError):
            encode(self.body, revision=2)

    def test_extension_trigger_cannot_be_removed_or_downgraded(self):
        item = dict(name="x-replay-required", critical=True, value=True)
        marked = encode(self.body, extensions=[item])
        for before, after in ((self.v1, marked), (marked, marked), (marked, self.v1),
                              (migrate(self.v1), migrate(self.v1))):
            self.assertTrue(replay_required(before, after))
        for bad in (dict(item, critical=False), dict(item, critical=1), dict(item, value=1),
                    dict(item, value=False), dict(item, name="x-unknown")):
            with self.assertRaises(ValueError):
                encode(self.body, extensions=[bad])
        note = dict(name="x-note", critical=False, value=["safe", None, False, 1])
        self.assertFalse(replay_required(self.v1, encode(self.body, extensions=[note])))
        self.assertTrue(replay_required(encode({"a": 1}), encode({"a": True})))
        with self.assertRaises(ValueError):
            encode(self.body, extensions=[note, dict(note, name="x-a")])

    def test_encoder_rejects_lossy_inputs_and_bounds_recursive_work(self):
        cyclic = []
        cyclic.append(cyclic)
        for value in (1.0, float("nan"), -1, 2**24 + 1, (1,), {1: "key"}, object(),
                      cyclic, "a" * 129, "non\nascii", "é", [["x" * 128] * 1000] * 1000):
            with self.assertRaises(ValueError):
                encode({"child": [value]})
            with self.assertRaises(ValueError):
                encode(self.body, extensions=[dict(name="x-note", critical=False, value={"child": value})])
        notes = [dict(name=f"x-a{i:02}", critical=False, value=None) for i in range(33)]
        self.assertEqual(decode(encode({}, extensions=notes[:32]))["extensions"], notes[:32])
        with self.assertRaises(ValueError):
            encode({}, extensions=notes)
        with self.assertRaises(ValueError):
            encode({}, extensions=iter(notes))
        edge = {"x": ['"\\' * 64, 2**24]}
        self.assertEqual(decode(encode(edge))["body"], edge)

    def test_decoder_bounds_bytes_depth_strings_numbers_and_duplicate_keys(self):
        for token in (b'{"a":1,"a":2}', b'{"a":1.0}', b'{"a":-1}', b'{"a":-0}', b'{"a":1e4}',
                      b'{"a":NaN}', b'{"a":16777217}', b'{"a":"' + b'x' * 129 + b'"}',
                      b'{"x":' + b'[' * 5000 + b']' * 5000 + b'}'):
            with self.assertRaises(ValueError):
                decode(encode({}).replace(b'"body":{}', b'"body":' + token))
        with self.assertRaises(ValueError):
            decode(b'x' * portable.MAX_BYTES + b'\n')
        with self.assertRaises(ValueError):
            decode(self.v1 + b'\n')

    def test_exact_capacity_includes_lf_and_migration_overhead(self):
        # A valid record can become too large after adding the mandatory migration.
        body = {"items": [""]}
        # Each extra 125-byte string costs 128 bytes with quotes and comma.
        count, padding = divmod(portable.MAX_BYTES - len(encode(body)), 128)
        body["items"] = ["z" * padding] + ["x" * 125] * count
        full = encode(body)
        self.assertEqual(len(full), portable.MAX_BYTES)
        self.assertEqual(decode(full)["body"], body)
        with self.assertRaises(ValueError):
            migrate(full)
        body["items"].append(0)
        with self.assertRaises(ValueError):
            encode(body)


class CandidateRecords(unittest.TestCase):
    def setUp(self):
        base = ROOT / "contracts/vectors/v1"
        self.records = {kind: (base / f"{kind}.json").read_bytes()
                        for kind in ("request", "graph", "bundle", "decision")}
        self.original = portable.pack(self.records["bundle"])
        self.migrated = migrate(self.original)

    def test_published_open_bridge_and_body_identity_survive(self):
        before = deepcopy(self.records)
        self.assertIsNone(portable.compare(self.original, self.migrated, **self.records))
        self.assertEqual(before, self.records)
        decision = evidence.decode(before["decision"])
        self.assertEqual(decision["disposition"], "INCONCLUSIVE")
        self.assertEqual(decision["findings"][0]["reasons"], ["MISSING_BRIDGE"])
        self.assertEqual(evidence.record_ref("bundle", decode(self.migrated)["body"]), decision["bundle"])
        for kind in ("request", "graph", "decision"):
            with self.assertRaises(ValueError):
                portable.pack(self.records[kind])

    def test_forged_decision_missing_rows_and_extension_drift(self):
        for kind, change in (("decision", dict(disposition="ACCEPTED")),
                             ("request", dict(entry="credit")), ("graph", dict(nodes=[]))):
            raw = evidence.canonical(dict(evidence.decode(self.records[kind]), **change))
            with self.assertRaises(ValueError):
                portable.compare(self.original, self.migrated, **dict(self.records, **{kind: raw}))
        old = evidence.decode(self.records["bundle"])
        old["submissions"].pop()
        raw = evidence.canonical(old)
        other = portable.pack(raw)
        with self.assertRaisesRegex(ValueError, "incorrect coverage"):
            portable.compare(other, migrate(other), **dict(self.records, bundle=raw))
        with self.assertRaisesRegex(ValueError, "migration changed"):
            portable.compare(self.original, migrate(other), **self.records)
        annotated = portable.pack(self.records["bundle"], extensions=[dict(name="x-note", critical=False, value=0)])
        with self.assertRaisesRegex(ValueError, "migration changed"):
            portable.compare(self.original, migrate(annotated), **self.records)


class ColdReplayControls(SourceFixture, unittest.TestCase):
    def snapshot(self):
        return dict(operation="replay", format=verification.FORMAT, plans=self.plans,
                    evaluations=self.complete(self.plans, b"packet", self.report))

    def test_real_plan_shapes_reject_cross_entry_and_changed_subject(self):
        first = self.snapshot()
        pairs = portable_checks.prepare(first, b"packet")
        portable_checks.check(pairs, self.snapshot(), b"packet", self.plans)
        with self.assertRaisesRegex(ValueError, "different candidate"):
            portable_checks.check(dict(pairs, credit=pairs["remaining"]), first, b"packet", self.plans)
        with self.assertRaisesRegex(ValueError, "missing portable entry"):
            portable_checks.check({"credit": pairs["credit"]}, first, b"packet", self.plans)
        with self.assertRaisesRegex(ValueError, "changed proof packet"):
            portable_checks.check(pairs, first, b"other", self.plans)
        with self.assertRaisesRegex(ValueError, "survived request drift"):
            portable_checks.reject_stale(pairs, first, b"packet")
        self.subject = self.report["subject"] = "0" * 64
        self.plans = self.plan()
        revised = self.snapshot()
        portable_checks.reject_stale(pairs, revised, b"packet")
        with self.assertRaisesRegex(ValueError, "changed portable plan"):
            portable_checks.check(pairs, first, b"packet", self.plans)

    def test_benchmark_rejects_missing_or_mixed_runs(self):
        rows = {p: dict(plan="1" * 64, packet="2" * 64, report="3" * 64, entries=2)
                for p in ("s0.transport", "s0.compare", "s4.reproduction")}
        portable_checks.validate(rows)
        for name in rows:
            with self.assertRaises(ValueError):
                portable_checks.validate({p: row for p, row in rows.items() if p != name})
            for key, bad in (("report", "9" * 64), ("plan", "8" * 64), ("packet", "7" * 64), ("entries", True)):
                with self.assertRaises(ValueError):
                    portable_checks.validate({**rows, name: {**rows[name], key: bad}})


if __name__ == "__main__":
    unittest.main()
