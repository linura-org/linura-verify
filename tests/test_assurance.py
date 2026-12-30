"""J1–J12 comparisons are development checks, never evidence for replay."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import assurance, closure_checks, evidence, identity_checks, native, object_checks, reference_checks  # noqa: E402
from tools import construction_checks, reader_checks, statement_checks  # noqa: E402


def differences(case):
    expected = case["expected"]
    links = dict(expected, graphRequest=expected["request"], bundleRequest=expected["request"],
                 bundleGraph=expected["graph"])
    return {(link, field) for link, ref in links.items() for field in ref
            if ref[field] != case["observed"][link][field]}


PROJECTIONS = {f"projection-{entry}-{variant}" for entry in ("credit", "remaining")
               for variant in ("original", "weaker", "reversed", "swapped", "assumptions", "premises",
                               "claim", "request", "unbound")}


class AdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        samples = list(assurance.corpus())
        cls.cases = {name: (case, result) for name, case, result in samples}
        if len(samples) != len(cls.cases):
            raise ValueError("duplicate comparison label")

    def test_vectors_and_full_scope(self):
        request, _, _, decision = assurance.vectors()
        case, result = self.cases["v1"]
        self.assertEqual(result["disposition"], decision["disposition"])
        self.assertEqual(result["reasons"], [row["reasons"] for row in decision["findings"]])
        self.assertEqual(case["expected"]["request"], evidence.record_ref("request", request))
        self.assertEqual(result["reasons"][0], ["MISSING_BRIDGE"])
        for name, size in (("model", 5), ("roots-63", 6), ("both", 12)):
            batch, accepted = self.cases[name]
            self.assertEqual(len(batch["required"]), size)
            self.assertEqual(accepted["disposition"], "ACCEPTED")
            for goal in batch["required"]:
                for dep in goal["deps"]:
                    self.assertLess(batch["order"].index(dep), batch["order"].index(goal["key"]["claim"]))

    def test_complete_mix_and_coverage(self):
        mixed = [result["disposition"] for name, (_, result) in self.cases.items() if name.startswith("mix-")]
        self.assertEqual(len(mixed), 16 * 9)
        self.assertEqual(set(mixed), set(evidence.SCHEMA["$defs"]["decision"]["properties"]["disposition"]["enum"]))
        roots = Counter(self.cases[f"roots-{i}"][1]["disposition"] for i in range(64))
        self.assertEqual(roots["ACCEPTED"], 1)
        self.assertEqual(self.cases["complementary"][1]["disposition"], "INCONCLUSIVE")
        self.assertEqual(self.cases["mix-0-CHECKED-COUNTEREXAMPLE"][1]["reasons"][0],
                         ["CHECKED", "COUNTEREXAMPLE", "PROOF_AND_REFUTATION"])

    def test_mutation_is_visible_to_both_readers(self):
        for name in ("cycle", "missing-root", "wrong-assumptions"):
            case, result = self.cases[name]
            self.assertNotEqual(case["required"], [row["goal"] for row in case["rows"]])
            self.assertEqual(result["disposition"], "INVALID")
        for name in ("graph-request", "bundle-request", "bundle-graph", "stale-bundle"):
            case, result = self.cases[name]
            self.assertEqual(len({link for link, _ in differences(case)}), 1)
            self.assertEqual(result["disposition"], "INVALID")
        for name in ("revoked-checker", "revoked-premise"):
            case, result = self.cases[name]
            self.assertEqual(case["issues"], [])
            self.assertEqual(result["disposition"], "INVALID")
            self.assertEqual(len(case["revoked"]), 1)

    def test_each_link_field_changes_in_isolation(self):
        seen = set()
        for name, (case, result) in self.cases.items():
            if not name.startswith("link-"):
                continue
            with self.subTest(case=name):
                self.assertEqual(result, dict(disposition="INVALID"))
                delta = differences(case)
                self.assertEqual(len(delta), 1)
                self.assertEqual(differences(assurance.symbols(case)), delta)
                self.assertTrue(seen.isdisjoint(delta))
                seen.update(delta)
        self.assertEqual(seen, {(link, field) for link in ("graphRequest", "bundleRequest", "bundleGraph",
                                                          "request", "graph", "bundle")
                               for field in ("kind", "revision", "bytes", "sha256")})

    def test_length_only_regression(self):
        case, _ = self.cases["link-decision-graph-bytes"]
        self.assertEqual(differences(case), {("graph", "bytes")})
        expected = case["expected"]["graph"]
        self.assertEqual(case["observed"]["graph"], dict(expected, bytes=expected["bytes"] + 1))
        self.assertEqual(expected, self.cases["roots-63"][0]["expected"]["graph"])

    def test_substitutions_leave_the_consumer_or_submission_fixed(self):
        base, _ = self.cases["roots-63"]
        before = deepcopy(base)
        controls = list(assurance.binding_controls(base))
        self.assertEqual(base, before)
        self.assertEqual(len(controls), 20)
        self.assertEqual(len({name for name, _, _ in controls}), 20)
        for name, batch, result in controls:
            with self.subTest(case=name):
                self.assertEqual(result, dict(disposition="INVALID"))
                _, role, field = name.split("-")
                encoded = assurance.symbols(batch)
                row = encoded["rows"][0]
                candidate = row["candidates"][0]
                if role == "statement":
                    left, right = row["goal"]["statement"], encoded["required"][0]["statement"]
                elif role == "approval":
                    left, right = encoded["approved"][0], candidate["checker"]
                else:
                    left, right = row["results"][0]["used"][role], candidate[role]
                self.assertEqual({k for k in right if left[k] != right[k]}, {field})
                self.assertEqual(batch["rows"][0]["candidates"], base["rows"][0]["candidates"])
                self.assertEqual(batch["required"], base["required"])
                self.assertFalse(differences(batch))

    def test_identity_projection_preserves_equality_and_enum_values(self):
        for name, (batch, _) in self.cases.items():
            encoded = assurance.symbols(batch)
            seen = {}

            def check(original, symbol, field=None):
                if field == "sha256":
                    self.assertEqual(bytes(symbol).decode("ascii"), original)
                elif field == "revoked":
                    self.assertEqual([bytes(row).decode("ascii") for row in symbol], original)
                elif field in ("kind", "code", "issues", "revision", "bytes"):
                    self.assertIs(type(original), type(symbol))
                    self.assertEqual(original, symbol)
                elif isinstance(original, str):
                    self.assertIs(type(symbol), int)
                    self.assertEqual(seen.setdefault(original, symbol), symbol)
                elif isinstance(original, list):
                    for left, right in zip(original, symbol, strict=True):
                        check(left, right)
                else:
                    self.assertEqual(set(original), set(symbol))
                    for k in original:
                        check(original[k], symbol[k], k)

            with self.subTest(case=name):
                check(dict(batch, bridge="B"), encoded)
                self.assertEqual(len(set(seen.values())), len(seen))

    def test_comparison_refuses_disagreement_or_truncated_output(self):
        case, result = self.cases["both"]
        rows = [("both", case, result)]
        result = dict(result, caseId=0, wireDisposition=result["disposition"])
        data = evidence.canonical(result)
        assurance.compare(rows, data)
        changed = deepcopy(result)
        changed["reasons"][0] = ["TIMEOUT"]
        for bad in (data[:-1], data * 2, b"", evidence.canonical(changed),
                    evidence.canonical(dict(result, disposition="INVALID")),
                    evidence.canonical(dict(result, wireDisposition="INVALID")),
                    evidence.canonical(dict(result, issues=["STALE_TRUST"]))):
            with self.assertRaises(ValueError):
                assurance.compare(rows, bad)

    def test_invalid_controls_cannot_repeat_or_swap_output(self):
        rows = list(assurance.binding_controls(self.cases["roots-63"][0]))[:2]

        def line(index):
            return evidence.canonical(dict(caseId=index, disposition="INVALID", wireDisposition="INVALID",
                                           issues=[], reasons=[["CHECKED"]] * 6))

        assurance.compare(rows, line(0) + line(1))
        with self.assertRaisesRegex(ValueError, "incomplete J1 rows"):
            assurance.compare(rows, line(0) + evidence.canonical(dict(caseId=1, disposition="INVALID",
                                                                     wireDisposition="INVALID", issues=[], reasons=[])))
        for data in (line(0) * 2, line(1) + line(0), line(False) + line(True)):
            with self.assertRaisesRegex(ValueError, "wrong J1 output"):
                assurance.compare(rows, data)

    def test_wire_controls_change_one_slice_and_keep_the_typed_verdict(self):
        batch, verdict = self.cases["roots-63"]
        before = deepcopy(batch)
        links = reference_checks.wire(batch)
        controls = list(reference_checks.controls(batch))
        self.assertEqual(len(controls), 12)
        for name, wire in controls:
            link, change = name.split("-")
            self.assertEqual([k for k in links if links[k] != wire[k]], [link])
            original = batch["observed"][link]
            expected = (links[link][:-1] if change == "truncated" else
                        list(reference_checks.fragment(dict(original, bytes=original["bytes"] + 1))))
            self.assertEqual(wire[link], expected)
        self.assertEqual(batch, before)
        case = dict(verdict, wireDisposition="INVALID")
        rows = [("control", batch, case)]
        assurance.compare(rows, evidence.canonical(dict(case, caseId=0)))
        for field, value in (("disposition", "INVALID"), ("wireDisposition", "ACCEPTED")):
            with self.assertRaisesRegex(ValueError, "disagreement"):
                assurance.compare(rows, evidence.canonical(dict(case, caseId=0, **{field: value})))

    def test_assurance_files_do_not_enter_public_replay(self):
        self.assertFalse(any("Admission" in path or "assurance" in path for path in native.CONSUMER_INPUTS))
        self.assertTrue({"lean/Reference.lean", "lean/RecordBinding.lean", "lean/RequestBinding.lean",
                         "lean/RecordIdentity.lean", "tools/identity_checks.py",
                         "lean/ObjectResolution.lean", "tools/object_checks.py",
                         "lean/ObjectClosure.lean", "tools/closure_checks.py",
                         "lean/ObjectReader.lean", "tools/object_reader.py", "tools/reader_checks.py",
                         "lean/StatementBinding.lean", "tools/statement_checks.py",
                         "lean/StatementConstruction.lean", "lean/StatementConstructionTests.lean",
                         "tools/construction_checks.py",
                         "tools/reference_checks.py"}.isdisjoint(native.CONSUMER_INPUTS))


class RecordChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        checks, cls.trials = assurance.record_suite()
        cls.records = checks
        cls.requests = {name: (case, result) for name, case, result in cls.trials}
        cls.checks = {name: (case, result) for name, case, result in checks}
        if len(checks) != len(cls.checks):
            raise ValueError("duplicate record check")

    def test_acceptance_and_limits(self):
        self.assertEqual({name for name, (_, ok) in self.checks.items() if ok},
                         {*PROJECTIONS, "model", "roots-63", "both", "wide", "eight", "declared-request",
                          "model-credit", "roots-63-credit", "missing-bridge",
                          "digest-request", "digest-graph", "digest-bundle"})
        for name, count in (("model", 5), ("roots-63", 6), ("both", 12), ("wide", 96), ("eight", 6)):
            case, _ = self.checks[name]
            rows = case["batch"]["rows"]
            self.assertEqual(len(rows), count)
            names = case["context"]["names"]
            self.assertEqual(len(names), len(set(names)))
            for key, data in case["packet"].items():
                record = evidence.decode(bytes(data))
                self.assertEqual(record["kind"], key)
                if key != "decision":
                    self.assertEqual(reference_checks.literal(evidence.record_ref(key, record)),
                                     case["batch"]["expected"][key])
            decision = evidence.decode(bytes(case["packet"]["decision"]))
            for row, finding in zip(rows, decision["findings"], strict=True):
                self.assertEqual(names[row["goal"]["key"]["target"]], finding["target"])
                self.assertEqual(finding["outcomes"], ["CHECKED"] * len(row["candidates"]))
                self.assertEqual(finding["reasons"], ["CHECKED"])
        self.assertEqual(len(self.checks["eight"][0]["batch"]["rows"][0]["candidates"]), 8)
        self.assertEqual(len(self.checks["wide"][0]["context"]["names"]), 27)

    def test_fixed_witness_and_single_record_mutations(self):
        base, _ = self.checks["roots-63"]
        for name, (case, ok) in self.checks.items():
            if ok or name == "v1" or name.startswith("declared-"):
                continue
            with self.subTest(name=name):
                fields = [k for k in base if base[k] != case[k]]
                self.assertEqual(len(fields), 1)
                if fields == ["packet"]:
                    self.assertEqual(sum(v != case["packet"][k] for k, v in base["packet"].items()), 1)
        for record, role in (("graph", "request"), ("bundle", "request"), ("bundle", "graph"),
                             ("decision", "request"), ("decision", "graph"), ("decision", "bundle")):
            case, ok = self.checks[f"{record}-{role}"]
            self.assertFalse(ok)
            before = bytes(base["packet"][record])
            after = bytes(case["packet"][record])
            self.assertEqual(len(before), len(after))
            original = evidence.decode(before)
            changed = evidence.decode(after)
            self.assertEqual({k for k in original if original[k] != changed[k]}, {role})
            self.assertEqual(case["wire"], base["wire"])

    def test_unanimous_stale_lengths(self):
        for role in ("graph", "bundle"):
            case, ok = self.checks[f"declared-{role}"]
            self.assertFalse(ok)
            self.assertFalse(differences(case["batch"]))
            raw = {k: bytes(v) for k, v in case["packet"].items()}
            decision = evidence.decode(raw["decision"])
            for key in ("graph", "bundle"):
                actual = evidence.reference(key, raw[key])
                expected = case["batch"]["expected"][key]
                if role == key:
                    actual["bytes"] += 1
                self.assertEqual(expected, reference_checks.literal(actual))
                self.assertEqual(reference_checks.literal(decision[key]), expected)
                self.assertEqual(bytes(case["wire"][key]), reference_checks.fragment(decision[key]))
            self.assertEqual(evidence.decode(raw["bundle"])["graph"], decision["graph"])

    def test_request_profiles_and_names(self):
        accepted = {name for name, (_, result) in self.requests.items() if result["identity"] is not None}
        self.assertEqual(accepted, {*PROJECTIONS, "model", "roots-63", "both", "wide", "eight",
                                    "model-credit", "roots-63-credit"})
        pairs = set()
        for name in accepted:
            trial, result = self.requests[name]
            self.assertTrue(result["accepted"])
            request = evidence.decode(bytes(trial["raw"]))
            pairs.add((request["profile"], request["entry"]))
            self.assertEqual(assurance.request_intent(request), trial["intent"])
            record = self.records[trial["recordId"]][1]
            raw = bytes(record["packet"]["decision"])
            self.assertEqual(result["identity"], reference_checks.literal(evidence.reference("decision", raw)))
            self.assertEqual(reference_checks.literal(evidence.record_ref("request", request)),
                             record["batch"]["expected"]["request"])
        self.assertEqual(pairs, {(p, f) for p in ("M0", "R0") for f in evidence.REGISTRY["functions"]})

    def test_repeated_stale_digests_are_isolated_at_identity_check(self):
        self.assertEqual({name for name, (_, r) in self.requests.items()
                          if r["accepted"] and r["identity"] is None},
                         {"digest-request", "digest-graph", "digest-bundle"})
        for role in ("request", "graph", "bundle"):
            trial, result = self.requests[f"digest-{role}"]
            _, case, ok = self.records[trial["recordId"]]
            self.assertTrue(ok and result["matched"])
            self.assertFalse(differences(case["batch"]))
            packet = dict(case["packet"], request=trial["raw"])
            for key, expected in case["batch"]["expected"].items():
                actual = reference_checks.literal(evidence.reference(key, bytes(packet[key])))
                delta = {field for field in actual if actual[field] != expected[field]}
                self.assertEqual(delta, {"sha256"} if key == role else set())
            with self.assertRaisesRegex(ValueError, "stale link"):
                evidence.check_chain(*(evidence.decode(bytes(packet[k]))
                                       for k in ("request", "graph", "bundle", "decision")))

    def test_hash_inputs_match_bytes_roles_and_published_vectors(self):
        suite = assurance.transport(self.records, self.trials)
        seen = set()
        for _, item, expected in identity_checks.probes(suite):
            self.assertEqual(set(item), {"rawId", "header", "kind", "digest"})
            data = bytes(suite["blobs"][item["rawId"]])
            key = item["kind"], data
            self.assertNotIn(key, seen)
            seen.add(key)
            self.assertEqual(bytes(item["header"]).split(bytes([0])),
                             [b"linura-verify", item["kind"].encode(), b"1", str(len(data)).encode(), b""])
            self.assertEqual(bytes(item["digest"]).decode(), expected["sha256"])
        for kind in ("request", "graph", "bundle", "decision"):
            vector = (ROOT / "contracts/vectors/v1" / f"{kind}.json").read_bytes()
            self.assertIn((kind, vector), seen)
            for size in (1, 9, 10, 99, 100, 999, 1000):
                self.assertIn((kind, bytes(i % 256 for i in range(size))), seen)
        for _, case, _ in self.records:
            for key, data in case["packet"].items():
                self.assertIn((key, bytes(data)), seen)
        for _, trial, _ in self.trials:
            self.assertIn(("request", bytes(trial["raw"])), seen)

    def test_sample_transport_preserves_every_batch_and_wire(self):
        inputs = [dict(caseId=i, batch=assurance.symbols(case), wire=reference_checks.wire(case))
                  for i, (_, case, _) in enumerate(assurance.corpus())]
        data = json.loads(evidence.canonical(assurance.sample_transport(inputs)))
        rebuilt = [dict(caseId=row["caseId"], batch=data["batches"][row["batchId"]],
                        wire=data["wires"][row["wireId"]]) for row in data["samples"]]
        self.assertEqual(rebuilt, inputs)
        self.assertLess(len(data["wires"]), len(inputs))

    def test_record_transport_preserves_every_byte(self):
        blobs = [list(range(256)), [0, 10, 34, 92, 0, 255], []]
        decoded = json.loads(assurance.record_transport(dict(blobs=blobs)))
        self.assertEqual([list(map(ord, raw)) for raw in decoded["blobs"]], blobs)
        with self.assertRaises(ValueError):
            assurance.record_transport(dict(blobs=[[256]]))

    def test_selection_is_independent_of_relinked_statements(self):
        suite = assurance.transport(self.records, self.trials)
        direct = list(object_checks.probes(self.records, self.trials))
        store = object_checks.extend(suite, direct)
        closures = list(closure_checks.probes(direct, self.trials, self.records, store))
        suite["closures"] = [data for _, data, _ in closures]
        with TemporaryDirectory() as work:
            reads = list(reader_checks.probes(suite, closures, store, work))
        suite["reads"] = [data for _, data, _ in reads]
        probes = list(statement_checks.probes(suite, reads, assurance.store_input))
        by_name = {name: (data, result["reference"]) for name, data, result in probes}
        self.assertEqual(len(probes), len(by_name))
        for i, (name, _, prior) in enumerate(reads):
            data, ref = by_name[name]
            self.assertEqual(data["readId"], i)
            if name.startswith("flat-projection-") and not name.endswith(("-original", "-unbound")):
                self.assertIsNotNone(prior["reference"])
                self.assertIsNone(ref)
                baseline = name.rsplit("-", 1)[0] + "-original"
                self.assertEqual(data["planId"], by_name[baseline][0]["planId"])
            else:
                self.assertEqual(ref, prior["reference"])
        changes = set(by_name) - {name for name, _, _ in reads}
        self.assertEqual(len(changes), 80)
        for label in changes:
            data, ref = by_name[label]
            self.assertIsNotNone(reads[data["readId"]][2]["reference"])
            self.assertIsNone(ref)
        for name in ("flat-wide", "flat-both", "flat-model", "flat-roots-63"):
            data, ref = by_name[name]
            self.assertIsNotNone(ref)
            plan = suite["plans"][data["planId"]]
            raw = suite["blobs"][plan["rawId"]]
            rows = [suite["choices"][i] for i in plan["rows"]]
            self.assertEqual(dict(request=raw, rows=rows), statement_checks.selection(evidence.decode(bytes(raw)), False))

        constructed = list(construction_checks.probes(suite, probes))
        labels = {name for name, _, _ in constructed}
        self.assertEqual(len(labels), len(constructed))
        self.assertEqual(labels, {"flat-model"} | {f"flat-{name}" for name in PROJECTIONS})
        for name, trial, outcome in constructed:
            plan, selected = by_name[name]
            self.assertEqual(plan["readId"], trial["readId"])
            self.assertEqual(set(trial), {"readId", "formula"})
            self.assertIsNotNone(reads[trial["readId"]][2]["reference"])
            if name.endswith("-original"):
                self.assertIsNotNone(selected)
                self.assertEqual(outcome["reference"], selected)
            else:
                self.assertIsNone(outcome["reference"])
                if name.endswith("-unbound") or name == "flat-model":
                    self.assertIsNotNone(selected)

    def test_r0_construction_matches_planner_and_handles_formula_boundaries(self):
        planned = construction_checks.plans(ROOT)
        examples = list(construction_checks.examples(planned, assurance.request_intent))
        lookup = {name: (data, result["projection"]) for name, data, result in examples}
        self.assertEqual(len(lookup), len(examples))
        for entry in native.ENTRIES:
            data, output = lookup[entry]
            request = planned[entry]["request"]
            self.assertEqual(data["intent"], assurance.request_intent(request))
            self.assertEqual(evidence.reference("contract", bytes(output["contract"])), request["contract"])
            statements = [json.loads(bytes(raw)) for raw in output["statements"]]
            self.assertEqual([row["claim"] for row in statements], list("BDEFST"))
            self.assertEqual(statements[0]["direction"], "source-to-model")
            self.assertEqual([evidence.reference("statement", bytes(raw)) for raw in output["statements"]],
                             [node["statement"] for node in planned[entry]["graph"]["nodes"]])
            for label in ("size-1", "size-16", "then-valid", "else-valid"):
                self.assertIsNotNone(lookup[f"{entry}-{label}"][1])
            for label in ("size-0", "size-17", "model", "overflow", "order", "width", "duplicate", "withheld",
                          "then-short", "else-short", "then-overflow", "else-overflow"):
                self.assertIsNone(lookup[f"{entry}-{label}"][1])
            self.assertEqual(lookup[f"{entry}-withheld"][0], dict(data, digest=[]))

    def test_j12_measurement_covers_both_entries_and_denial(self):
        valid = dict(claims={entry: list("BDEFST") for entry in native.ENTRIES}, cases=8, withheld=2)
        construction_checks.validate_measurement({"j12.projections": valid})
        for details in ({}, dict(valid, claims={"credit": list("BDEFST")}),
                        dict(valid, withheld=True), dict(valid, withheld=0), dict(valid, withheld=8)):
            with self.assertRaisesRegex(ValueError, "J12"):
                construction_checks.validate_measurement({"j12.projections": details})

    def test_resolution_uses_each_direct_object_once(self):
        probes = list(object_checks.probes(self.records, self.trials))
        by_name = {name: (data, expected) for name, data, expected in probes}
        self.assertEqual(len(by_name), len(probes))
        self.assertEqual({name: len(data[1]) for name, (data, ref) in by_name.items() if ref},
                         {**dict.fromkeys(PROJECTIONS, 26), "roots-63": 19, "reordered": 19, "roots-63-credit": 19, "model": 16,
                          "model-credit": 16, "both": 20, "wide": 34, "eight": 26})
        (_, full), decision = by_name["roots-63"]
        self.assertEqual(by_name["reordered"][1], decision)
        for i, (ref, raw) in enumerate(full):
            self.assertEqual(evidence.reference(ref["kind"], raw), ref)
            label = f"{i}-{ref['kind']}"
            self.assertEqual(by_name[f"missing-{label}"][0][1], full[:i] + full[i + 1:])
            _, altered = by_name[f"changed-{label}"][0]
            self.assertEqual(altered[i][0], ref)
            self.assertEqual(len(altered[i][1]), len(raw))
            self.assertNotEqual(altered[i][1], raw)
        for label in ("undeclared", "duplicate", "conflict", "truncated", "revision", "wrong-kind",
                      "both-missing-configuration", "wide-missing-configuration", "eight-missing-proof",
                      "revoked", "digest-request", "v1"):
            self.assertIsNone(by_name[label][1])
        for label in ("revoked", "digest-request"):
            self.assertEqual(by_name[label][0][1], full)

    def test_resolution_transport_preserves_bindings_and_hashes_actual_bytes(self):
        probes = list(object_checks.probes(self.records, self.trials))
        suite = {}
        object_checks.extend(suite, probes)
        self.assertEqual(set(suite), {"objects", "resolutions"})
        objects = suite["objects"]
        for item in objects:
            self.assertEqual(set(item), {"raw", "ref", "header", "digest"})
            raw, kind = bytes(item["raw"]), item["ref"]["kind"]
            self.assertEqual(bytes(item["digest"]).decode("ascii"), evidence.reference(kind, raw)["sha256"])
            self.assertEqual(bytes(item["header"]).split(bytes([0])),
                             [b"linura-verify", kind.encode(), b"1", str(len(raw)).encode(), b""])
        for i, (trial, (_, (request, supplied), _)) in enumerate(zip(suite["resolutions"], probes, strict=True)):
            self.assertEqual(set(trial), {"caseId", "requestId", "objectIds"})
            self.assertEqual((trial["caseId"], trial["requestId"]), (i, request))
            recovered = [(objects[j]["ref"], bytes(objects[j]["raw"])) for j in trial["objectIds"]]
            self.assertEqual(recovered, [(reference_checks.literal(ref), raw) for ref, raw in supplied])

    def test_closure_extends_every_direct_case_and_preserves_the_decision(self):
        direct = list(object_checks.probes(self.records, self.trials))
        suite = {}
        store = object_checks.extend(suite, direct)
        probes = list(closure_checks.probes(direct, self.trials, self.records, store))
        by_name = {name: (data, ref) for name, data, ref in probes}
        self.assertEqual(len(probes), len(by_name))
        self.assertEqual({name[5:] for name in by_name if name.startswith("flat-")},
                         {name for name, _, _ in direct})
        for name, (request_id, supplied), expected in direct:
            data, value = by_name[f"flat-{name}"]
            self.assertEqual((data["requestId"], value), (request_id, expected))
            self.assertEqual([item["objectId"] for item in data["entries"]],
                             [store(*obj) for obj in supplied])
        decision = by_name["flat-roots-63"][1]
        passing = {name: value for name, (_, value) in by_name.items()
                   if not name.startswith("flat-") and value is not None}
        self.assertEqual(passing, dict.fromkeys(("diamond", "reverse", "same-bytes", "repeated",
                                                "extra-witness"), decision))
        for name in ("self", "cycle", "back-to-root", "hidden-edge", "swapped-edge", "invented-edge",
                     "missing-leaf", "undecoded-leaf", "stale-leaf", "wrong-level", "duplicate",
                     "wrong-length", "extra-model", "wrong-decoder-kind", "extra-unknown"):
            self.assertIsNone(by_name[name][1])

    def test_closure_certificate_cannot_define_consumer_answers(self):
        direct = list(object_checks.probes(self.records, self.trials))
        suite = {}
        store = object_checks.extend(suite, direct)
        cases = {name: data for name, data, _ in closure_checks.probes(direct, self.trials, self.records, store)}
        base = cases["diamond"]
        for name, data in cases.items():
            self.assertEqual(set(data), {"entries", "decoder", "requestId"})
            for field in ("entries", "decoder"):
                fields = {"objectId", "deps"} | ({"level"} if field == "entries" else set())
                for row in data[field]:
                    self.assertEqual(set(row), fields)
                    self.assertIn(row["objectId"], range(len(suite["objects"])))
        for name in ("hidden-edge", "swapped-edge", "invented-edge", "wrong-level"):
            self.assertEqual(base["decoder"], cases[name]["decoder"])
            self.assertNotEqual(base["entries"], cases[name]["entries"])
        for name in ("undecoded-leaf", "wrong-decoder-kind", "unreported-import"):
            self.assertEqual(base["entries"], cases[name]["entries"])
            self.assertNotEqual(base["decoder"], cases[name]["decoder"])
        self.assertEqual(base["entries"][::-1], cases["reverse"]["entries"])

    def test_valid_request_can_disagree_with_an_accepted_packet(self):
        for label in ("declared-request", "missing-bridge", "roots-63-retargeted", "both-configuration-swap"):
            trial, result = self.requests[label]
            _, case, ok = self.records[trial["recordId"]]
            self.assertTrue(ok)
            self.assertEqual(result, dict(valid=True, matched=False, accepted=False, identity=None))
            raw = bytes(trial["raw"])
            request = evidence.decode(raw)
            expected = case["batch"]["expected"]["request"]
            if label == "declared-request":
                self.assertEqual(expected["bytes"], len(raw) + 1)
            else:
                self.assertEqual(expected["bytes"], len(raw))
            if label == "missing-bridge":
                self.assertEqual(reference_checks.literal(evidence.record_ref("request", request)), expected)
                self.assertEqual(request["profile"], "R0")
                self.assertNotIn(case["batch"]["bridge"], case["batch"]["claims"])
            if label == "both-configuration-swap":
                self.assertNotEqual(assurance.request_intent(request), trial["intent"])

    def test_target_order_is_strict_ascii(self):
        for label in ("prefix", "dash", "digit", "underscore"):
            for direction in ("ascending", "descending"):
                _, result = self.requests[f"both-{label}-{direction}"]
                self.assertEqual(result, dict(valid=direction == "ascending", matched=False, accepted=False, identity=None))
        for label in ("both-repeated", "both-duplicate-name", "both-reversed"):
            self.assertFalse(self.requests[label][1]["valid"])

    def test_transport_preserves_every_batch_and_hides_results(self):
        data = json.loads(evidence.canonical(assurance.transport(self.records, self.trials)))
        self.assertEqual(set(data), {"batches", "checks", "requests", "blobs", "hashes"})
        self.assertLess(len(data["batches"]), len(self.records))
        blobs = data["blobs"]
        self.assertEqual(len(set(map(bytes, blobs))), len(blobs))
        self.assertLess(len(blobs), 3 * len(self.records) + len(self.trials))
        for i, (item, (_, case, _)) in enumerate(zip(data["checks"], self.records, strict=True)):
            self.assertEqual(item.pop("caseId"), i)
            batch = data["batches"][item.pop("batchId")]
            packet = {key: blobs[item.pop(f"{key}Id")] for key in case["packet"]}
            self.assertEqual(dict(item, batch=batch, packet=packet), case)
        for i, (item, (_, trial, _)) in enumerate(zip(data["requests"], self.trials, strict=True)):
            self.assertEqual(set(item), {"caseId", "recordId", "intent", "rawId"})
            item["raw"] = blobs[item.pop("rawId")]
            self.assertEqual(item, dict(caseId=i, **trial))
            self.assertIn(item["recordId"], range(len(self.records)))

    def test_request_results_bind_the_record_and_all_three_checks(self):
        checks = self.trials[:2]
        lines = [evidence.canonical(dict(caseId=i, recordId=trial["recordId"], **expected))
                 for i, (_, trial, expected) in enumerate(checks)]
        assurance.compare_requests(checks, lines)
        for field in ("caseId", "recordId", "valid", "matched", "accepted", "identity"):
            changed = json.loads(lines[0])
            changed[field] = 1 if field.endswith("Id") else not changed[field]
            with self.assertRaises(ValueError):
                assurance.compare_requests(checks, [evidence.canonical(changed), lines[1]])
        for bad in (lines[:1], lines[::-1], lines + lines):
            with self.assertRaises(ValueError):
                assurance.compare_requests(checks, bad)

    def test_exact_record_results(self):
        checks = [("accepted", {}, True), ("refused", {}, False)]
        yes = evidence.canonical(dict(caseId=0, accepted=True))
        no = evidence.canonical(dict(caseId=1, accepted=False))
        assurance.compare_records(checks, [yes, no])
        for bad in ([yes], [no, yes], [yes, yes], [yes, no, no],
                    [evidence.canonical(dict(caseId=0, accepted=1)), no],
                    [yes, evidence.canonical(dict(caseId=1, accepted=False, extra=True))]):
            with self.assertRaises(ValueError):
                assurance.compare_records(checks, bad)


class ReferenceProbes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probes = list(assurance.reference_probes())
        cls.probes = {name: (probe, expected) for name, probe, expected in probes}
        if len(probes) != len(cls.probes):
            raise ValueError("duplicate probe")

    def test_all_embedded_kinds_and_limits(self):
        kinds = set(evidence.SCHEMA["$defs"]["ref"]["properties"]["kind"]["enum"]) - {"decision"}
        self.assertEqual(len(kinds), 18)
        for kind in kinds:
            limit = evidence.MAX_RECORD if kind in ("request", "graph", "bundle") else evidence.MAX_OBJECT
            for size in (0, 1, limit, limit + 1):
                probe, result = self.probes[f"{kind}-size-{size}"]
                self.assertEqual(probe["role"], "payload" if kind in ("proof", "witness") else kind)
                if 1 <= size <= limit:
                    self.assertEqual((result["kind"], result["bytes"]), (kind, size))
                    self.assertEqual(bytes(probe["raw"]), evidence.canonical(result)[:-1])
                else:
                    self.assertIsNone(result)
            self.assertIsNotNone(self.probes[f"{kind}-original"][1])
            for label in ("wrong-role", "revision"):
                self.assertIsNone(self.probes[f"{kind}-{label}"][1])
        with self.assertRaisesRegex(ValueError, "incomplete reference coverage"):
            list(reference_checks.probes(assurance.vectors()))

    def test_every_decimal_transition_preserves_the_remaining_fields(self):
        for name, (_, original) in self.probes.items():
            if not name.endswith("-original"):
                continue
            kind = original["kind"]
            limit = evidence.MAX_RECORD if kind in ("request", "graph", "bundle") else evidence.MAX_OBJECT
            sizes = {original["bytes"], limit}
            for label, (probe, result) in self.probes.items():
                if not label.startswith(f"{kind}-decimal-"):
                    continue
                size = int(label.rsplit("-", 1)[1])
                self.assertNotIn(size, sizes)
                self.assertEqual(result, dict(original, bytes=size))
                self.assertEqual(bytes(probe["raw"]), evidence.canonical(result)[:-1])
                sizes.add(size)
            power = 10
            while power <= limit:
                self.assertTrue({power - 1, power, power + 1} <= sizes)
                power *= 10

    def test_all_digest_bytes_and_truncations(self):
        full, _ = self.probes["configuration-size-16777216"]
        self.assertEqual(len(full["raw"]), 130)
        for cut in range(130):
            probe, result = self.probes[f"configuration-prefix-{cut}"]
            self.assertEqual(len(probe["raw"]), cut)
            self.assertIsNone(result)
        for byte in range(256):
            probe, result = self.probes[f"configuration-digest-{byte}"]
            self.assertEqual(probe["raw"][-3], byte)
            self.assertEqual(result is not None, byte in b"0123456789abcdef")
        for label in ("duplicate", "unknown", "space", "extra-lf", "escaped", "long-digest"):
            probe, result = self.probes[f"model-{label}"]
            self.assertLessEqual(len(probe["raw"]), 130)
            self.assertIsNone(result)

    def test_output_requires_exact_fields_and_order(self):
        names = ("model-original", "model-duplicate")
        probes = [(name, *self.probes[name]) for name in names]
        first = dict(probes[0][2], sha256=list(probes[0][2]["sha256"].encode("ascii")))
        ok = evidence.canonical(dict(caseId=0, reference=first))
        refusal = evidence.canonical(dict(caseId=1, reference=None))
        reference_checks.compare(probes, [ok, refusal])
        for bad in ([ok], [ok, ok], [refusal, ok], [ok, refusal, refusal],
                    [evidence.canonical(dict(caseId=False, reference=first)), refusal],
                    [evidence.canonical(dict(caseId=0, reference=dict(first, revision=True))), refusal]):
            with self.assertRaises(ValueError):
                reference_checks.compare(probes, bad)
