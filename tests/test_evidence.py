"""Byte vectors and adverse cases for S0.2. Findings in these tests are simulated."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
VECTORS = ROOT / "contracts/vectors/v1"
from tools.object_checks import sample_bytes  # noqa: E402
from tools.evidence import (MAX_COUNT, MAX_OBJECT, MAX_RECORD, MAX_TOTAL, SCHEMA,  # noqa: E402
                            canonical, check_chain, check_inventory, check_plan, decode, derive_decision,
                            reference, references, scan)


def encode_by_hand(value):
    """Independent encoder for the printable ASCII vocabulary of the vectors."""
    def emit(item):
        if type(item) is int:
            return str(item).encode("ascii")
        if isinstance(item, str):
            raw = item.encode("ascii").replace(b"\\", b"\\\\").replace(b'"', b'\\"')
            return b'"' + raw + b'"'
        if isinstance(item, list):
            return b"[" + b",".join(map(emit, item)) + b"]"
        if isinstance(item, dict):
            pairs = (emit(k) + b":" + emit(item[k]) for k in sorted(item))
            return b"{" + b",".join(pairs) + b"}"
        raise TypeError(item)
    return emit(value) + b"\n"


def sample(kind, label=""):
    # A deterministic stand-in for an external object, never an actual proof.
    return reference(kind, sample_bytes(kind, label))


def candidate(kind):
    return {"checker": sample("checker"), "origin": sample("origin"), "payload": sample(kind)}


def records():
    request = {
        "kind": "request", "revision": 1, "entry": "remaining", "profile": "R0",
        "mode": "experimental", "action": "evaluate",
        "targets": [{"target": "cpu", "configuration": sample("configuration")}],
        **{role: sample(role) for role in ("model", "source", "mapping", "semantics",
                                          "contract", "policy", "trust")},
    }
    req = reference("request", canonical(request))
    graph = {"kind": "graph", "revision": 1, "request": req, "coverage": sample("coverage"),
             "nodes": []}
    bundle = {"kind": "bundle", "revision": 1, "request": req, "submissions": []}
    decision = {"kind": "decision", "revision": 1, "request": req, "audit": sample("audit"),
                "findings": [], "issues": [], "disposition": "INCONCLUSIVE"}
    for claim, deps in (("B", "DT"), ("D", ""), ("E", "D"), ("F", "ST"), ("S", "D"), ("T", "D")):
        row = {"target": "cpu", "claim": claim}
        premises = ["host", "kernel", "model"]
        if claim == "B":
            premises = ["frontend", *premises, "resources"]
        graph["nodes"].append(dict(row, statement=sample("statement", claim),
                                   assumptions=premises, requires=list(deps)))
        bundle["submissions"].append(dict(row, candidates=[]))
        reason = "MISSING_BRIDGE" if claim == "B" else "OPEN_GOAL"
        decision["findings"].append(dict(row, outcomes=[], reasons=[reason]))
    bundle["graph"] = decision["graph"] = reference("graph", canonical(graph))
    decision["bundle"] = reference("bundle", canonical(bundle))
    return request, graph, bundle, decision


class EncodingTests(unittest.TestCase):
    def test_published_vectors(self):
        doc = (ROOT / "docs/evidence-format.md").read_text(encoding="utf-8")
        for value in records():
            kind = value["kind"]
            data = (VECTORS / f"{kind}.json").read_bytes()
            self.assertEqual(encode_by_hand(value), data)
            self.assertEqual(canonical(value), data)
            self.assertEqual(decode(data), value)
            digest = reference(kind, data)["sha256"]
            self.assertIn(f"/{kind}.json) | {len(data)} | `{digest}` |", doc)
        check_chain(*records())

    def test_formatting_preserves_values_but_invalidates_vector_bytes(self):
        for record in records():
            kind = record["kind"]
            data = (VECTORS / f"{kind}.json").read_bytes()
            formatted = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("ascii")
            for variant in (formatted, data[:-1] + b"\r\n"):
                with self.subTest(kind=kind, size=len(variant)):
                    self.assertEqual(json.loads(variant), record)
                    self.assertNotEqual(reference(kind, data)["sha256"], reference(kind, variant)["sha256"])
                    with self.assertRaises(ValueError):
                        decode(variant)

    def test_process_status_and_reason_inventory(self):
        doc = (ROOT / "docs/evidence-format.md").read_text(encoding="utf-8")
        statuses = {"INVALID": 2, "REFUTED": 3, "UNSUPPORTED": 4, "INCONCLUSIVE": 5, "ACCEPTED": 0}
        decision = SCHEMA["$defs"]["decision"]["properties"]
        finding = SCHEMA["$defs"]["finding"]["properties"]
        self.assertEqual(set(decision["disposition"]["enum"]), set(statuses))
        codes = set(finding["reasons"]["items"]["enum"]) | set(decision["issues"]["items"]["enum"])
        documented = set()
        for name, number in statuses.items():
            prefix = f"| `{name}` | {number} |"
            rows = [line for line in doc.splitlines() if line.startswith(prefix)]
            self.assertEqual(len(rows), 1)
            documented.update(rows[0][len(prefix):].split("`")[1::2])
        self.assertEqual(codes, documented)

    def test_escaping_and_order(self):
        value = {"z": [0, MAX_OBJECT], "a": 'x"y\\z'}
        expected = b'{"a":"x\\"y\\\\z","z":[0,16777216]}\n'
        self.assertEqual(canonical(value), expected)
        self.assertEqual(encode_by_hand(value), expected)
        scan(expected)

    def test_reference_domain_and_content(self):
        data = b"source\n"
        ref = reference("source", data)
        self.assertNotEqual(ref["sha256"], reference("proof", data)["sha256"])
        self.assertNotEqual(ref["sha256"], reference("source", b"source\r\n")["sha256"])

    def test_noncanonical_and_malformed(self):
        data = canonical(records()[0])
        bad = [data[:-1], data + b"\n", data + data, b"\xef\xbb\xbf" + data, data[:-2] + b"\n",
               data.replace(b":", b": ", 1), data.replace(b"cpu", b"cp\\u0075"),
               data.replace(b"cpu", b"cp\xff"), data.replace(b'"target":', b'"target":"cpu","target":'),
               data.replace(b'"entry":"remaining","kind":"request"',
                            b'"kind":"request","entry":"remaining"')]
        for number in (b"1.0", b"1e0", b"true", b"null", b"-0", b"NaN", b"01", b"16777217"):
            bad.append(data.replace(b'"revision":1', b'"revision":' + number, 1))
        for index, raw in enumerate(bad):
            with self.subTest(index=index), self.assertRaises(ValueError):
                decode(raw)

    def test_wrong_reference_fields(self):
        request = records()[0]
        for patch in ({"sha256": "a" * 63}, {"sha256": "A" * 64}, {"bytes": MAX_OBJECT + 1},
                      {"kind": "proof"}, {"revision": True}, {"url": "remote"}):
            changed = dict(request, model={**request["model"], **patch})
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                decode(canonical(changed))

    def test_limits(self):
        for valid, invalid in ((b"[" * 12 + b"]" * 12, b"[" * 13 + b"]" * 13),
                               (b'"' + b"x" * 128 + b'"', b'"' + b"x" * 129 + b'"'),
                               (b" " * (MAX_RECORD - 1), b" " * MAX_RECORD)):
            scan(valid + b"\n")
            with self.assertRaises(ValueError):
                scan(invalid + b"\n")

    def test_critical_fields_and_scope(self):
        request, graph, bundle, decision = records()
        for record in (request, graph, bundle, decision):
            for patch in ({"revision": 2}, {"authorized": "yes"}):
                with self.assertRaises(ValueError):
                    decode(canonical(dict(record, **patch)))
        for patch in ({"profile": "M0"}, {"targets": []}, {"targets": request["targets"] * 17},
                      {"trust": request["policy"]}, {"trust": dict(request["trust"], revision=2)},
                      {"trust": dict(request["trust"], bytes=0)}, {"mode": "production"}):
            with self.assertRaises(ValueError):
                decode(canonical(dict(request, **patch)))
        del request["mapping"]
        with self.assertRaises(ValueError):
            decode(canonical(request))
        del request["source"]
        request["profile"] = "M0"
        decode(canonical(request))
        check_plan(request, dict(graph, nodes=graph["nodes"][1:]))


class InventoryTests(unittest.TestCase):
    def test_limits_include_shared_objects_only_once(self):
        refs = [dict(sample("proof", str(i)), bytes=MAX_OBJECT) for i in range(4)]
        self.assertEqual(check_inventory(refs + refs), MAX_TOTAL)
        extra = dict(sample("proof", "extra"), bytes=1)
        with self.assertRaisesRegex(ValueError, "inventory limit"):
            check_inventory([*refs, extra])
        with self.assertRaisesRegex(ValueError, "conflicting lengths"):
            check_inventory([extra, dict(extra, bytes=2)])

    def test_object_count_boundary(self):
        refs = [sample("statement", str(i)) for i in range(MAX_COUNT)]
        self.assertEqual(check_inventory(refs), sum(obj["bytes"] for obj in refs))
        with self.assertRaisesRegex(ValueError, "inventory limit"):
            check_inventory([*refs, sample("audit")])

    def test_record_links_have_the_smaller_metadata_limit(self):
        graph = records()[1]
        graph["request"]["bytes"] = MAX_RECORD
        decode(canonical(graph))
        graph["request"]["bytes"] += 1
        with self.assertRaises(ValueError):
            decode(canonical(graph))

    def test_reference_field_roles(self):
        values = list(records())
        values[2]["submissions"][0]["candidates"].append(candidate("witness"))
        for record in values:
            for obj in references(record):
                original = obj["kind"]
                obj["kind"] = "policy" if original != "policy" else "trust"
                with self.subTest(role=original), self.assertRaises(ValueError):
                    decode(canonical(record))
                obj["kind"] = original


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.request, self.graph, self.bundle, self.decision = records()

    def compare(self):
        self.decision["bundle"] = reference("bundle", canonical(self.bundle))
        check_chain(self.request, self.graph, self.bundle, self.decision)

    def report(self, index, kinds, codes, *, outcomes=None):
        self.bundle["submissions"][index]["candidates"] = [candidate(kind) for kind in kinds]
        if outcomes is None:
            outcomes = codes[:len(kinds)]
        self.decision["findings"][index].update(reasons=codes, outcomes=outcomes)

    def all_checked(self):
        for index in range(6):
            self.report(index, ["proof"], ["CHECKED"])
        self.decision["disposition"] = "ACCEPTED"
        self.compare()

    def derive(self):
        return derive_decision(self.request, self.graph, self.bundle, audit=self.decision["audit"],
                               findings=self.decision["findings"], issues=self.decision["issues"])

    def test_no_provisional_success_for_unknown_codes(self):
        self.all_checked()
        self.assertEqual(self.derive(), self.decision)
        self.decision["issues"] = ["UNKNOWN"]
        with self.assertRaises(ValueError):
            self.derive()
        self.decision["issues"] = []
        self.report(1, ["proof", "witness"], ["CHECKED", "UNKNOWN"])
        with self.assertRaises(ValueError):
            self.derive()

    def test_derivation_rejects_misaligned_findings(self):
        self.all_checked()
        rows = self.decision["findings"]
        for changed in (list(reversed(rows)), [dict(row, target="other") for row in rows],
                        [rows[1], *rows[1:]], rows[1:]):
            self.decision["findings"] = changed
            with self.assertRaisesRegex(ValueError, "incorrect coverage"):
                self.derive()

    def test_incomplete_relinked_graph_cannot_define_its_own_scope(self):
        self.all_checked()
        self.graph["nodes"].pop(0)
        self.bundle["submissions"].pop(0)
        self.decision["findings"].pop(0)
        self.bundle["graph"] = reference("graph", canonical(self.graph))
        with self.assertRaisesRegex(ValueError, "incorrect roots"):
            self.derive()

    def test_record_bytes_count_toward_inventory(self):
        self.all_checked()
        # All four lengths have eight digits, keeping the metadata size constant.
        for i in range(4):
            payload = dict(sample("proof", str(i)), bytes=MAX_OBJECT)
            self.bundle["submissions"][i]["candidates"][0]["payload"] = payload
        self.decision["bundle"] = reference("bundle", canonical(self.bundle))
        chain = [self.request, self.graph, self.bundle, self.decision]
        metadata = sum(len(canonical(record)) for record in chain)
        external = {(ref["kind"], ref["sha256"]): ref["bytes"] for ref in references(chain)
                    if ref["kind"] not in {"request", "graph", "bundle"} and ref["bytes"] != MAX_OBJECT}
        payload["bytes"] -= metadata + sum(external.values())
        self.compare()
        payload["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "inventory limit"):
            self.compare()

    def test_unreported_second_candidate_cannot_pass(self):
        self.all_checked()
        for kind in ("witness", "proof"):
            second = dict(candidate(kind), payload=sample(kind, "second"))
            row = self.bundle["submissions"][1]
            row["candidates"] = sorted([candidate("proof"), second],
                                       key=lambda c: (c["payload"]["kind"], c["payload"]["sha256"]))
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "candidate count"):
                self.compare()
        # Two separate successes have one summary reason but still need two results.
        self.decision["findings"][1]["outcomes"] = ["CHECKED", "CHECKED"]
        self.compare()

    def test_unresolved_witness_cannot_be_hidden(self):
        self.all_checked()
        self.report(1, ["proof", "witness"], ["CHECKED"], outcomes=["CHECKED", "TIMEOUT"])
        with self.assertRaisesRegex(ValueError, "incorrect finding summary"):
            self.compare()
        self.decision["findings"][1]["reasons"].append("TIMEOUT")
        with self.assertRaisesRegex(ValueError, "incorrect disposition"):
            self.compare()
        self.decision["disposition"] = "INCONCLUSIVE"
        self.compare()

    def test_outcomes_must_match_position_and_kind(self):
        self.report(1, ["proof", "witness"], ["CHECKED", "COUNTEREXAMPLE", "PROOF_AND_REFUTATION"],
                    outcomes=["COUNTEREXAMPLE", "CHECKED"])
        with self.assertRaisesRegex(ValueError, "no witness candidate"):
            self.compare()
        self.report(1, ["witness"], ["CHECKED"])
        with self.assertRaisesRegex(ValueError, "no proof candidate"):
            self.compare()
        self.report(1, ["proof"], ["CHECKED"], outcomes=["CHECKED", "CHECKED"])
        with self.assertRaisesRegex(ValueError, "candidate count"):
            self.compare()

    def test_mixed_candidate_and_global_failures(self):
        self.all_checked()
        self.report(0, ["proof"], ["UNSUPPORTED_FEATURE"])
        self.decision.update(issues=["STALE_TRUST"], disposition="UNSUPPORTED")
        self.compare()
        self.decision.update(issues=["REVOKED_CHECKER", "STALE_TRUST"], disposition="INVALID")
        self.compare()
        self.decision.update(issues=[])
        self.report(0, ["proof"], ["INVALID_EVIDENCE"])
        self.compare()

    def test_subject_policy_and_configuration_drift(self):
        for field in ("source", "mapping", "contract", "semantics", "trust", "policy", "model"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "stale link"):
                check_chain(dict(self.request, **{field: sample(field, "new")}),
                            self.graph, self.bundle, self.decision)
        self.request["targets"][0]["configuration"] = sample("configuration", "new")
        with self.assertRaisesRegex(ValueError, "stale link"):
            self.compare()

    def test_missing_duplicate_foreign_or_reordered_rows(self):
        rows = self.bundle["submissions"]
        for changed in (rows[1:], [rows[1], *rows[1:]], list(reversed(rows)),
                        [dict(rows[0], target="gpu"), *rows[1:]]):
            self.bundle["submissions"] = changed
            with self.assertRaisesRegex(ValueError, "incorrect coverage"):
                self.compare()

    def test_cycles_weaker_premises_and_omitted_targets(self):
        for patch in ({"requires": ["B"]}, {"requires": ["D"]}, {"assumptions": ["host"]}):
            graph = deepcopy(self.graph)
            graph["nodes"][0].update(patch)
            with self.assertRaises(ValueError):
                check_plan(self.request, graph)
        self.request["targets"].append({"target": "gpu", "configuration": sample("configuration", "gpu")})
        with self.assertRaisesRegex(ValueError, "incorrect roots"):
            check_plan(self.request, self.graph)

    def test_relinked_bundle_cannot_replace_consumer_graph(self):
        altered = deepcopy(self.graph)
        altered["nodes"][0]["statement"] = sample("statement", "weaker")
        changed = reference("graph", canonical(altered))
        self.bundle["graph"] = self.decision["graph"] = changed
        with self.assertRaisesRegex(ValueError, "stale link"):
            self.compare()

    def test_stale_decision_for_changed_bundle(self):
        self.report(0, ["proof"], ["TIMEOUT"])
        with self.assertRaisesRegex(ValueError, "stale link"):
            check_chain(self.request, self.graph, self.bundle, self.decision)

    def test_complementary_targets_cannot_pool_proofs(self):
        self.request["targets"].append({"target": "gpu", "configuration": sample("configuration", "gpu")})
        for record, field in ((self.graph, "nodes"), (self.bundle, "submissions"),
                              (self.decision, "findings")):
            record["request"] = reference("request", canonical(self.request))
            record[field] += [dict(row, target="gpu") for row in record[field]]
        graph_ref = reference("graph", canonical(self.graph))
        self.bundle["graph"] = self.decision["graph"] = graph_ref
        # CPU lacks B. GPU has B and its prerequisites D and T, but lacks E, F and S.
        for index in (1, 2, 3, 4, 5, 6, 7, 11):
            self.report(index, ["proof"], ["CHECKED"])
        self.compare()
        self.decision["disposition"] = "ACCEPTED"
        with self.assertRaisesRegex(ValueError, "incorrect disposition"):
            self.compare()

    def test_no_verdict_without_candidates(self):
        self.decision["disposition"] = "ACCEPTED"
        with self.assertRaisesRegex(ValueError, "incorrect disposition"):
            self.compare()
        self.report(0, [], ["CHECKED"])
        with self.assertRaisesRegex(ValueError, "incorrect finding summary"):
            self.compare()

    def test_missing_bridge_and_open_prerequisite(self):
        self.report(0, ["proof"], ["CHECKED"])
        with self.assertRaisesRegex(ValueError, "open premise"):
            self.compare()
        self.report(0, [], ["MISSING_BRIDGE"])
        for index in range(1, 6):
            self.report(index, ["proof"], ["CHECKED"])
        self.compare()
        self.report(0, ["proof"], ["CHECKED"])
        self.decision["disposition"] = "ACCEPTED"
        self.compare()
        self.decision["issues"] = ["STALE_TRUST"]
        with self.assertRaisesRegex(ValueError, "incorrect disposition"):
            self.compare()

    def test_conflict_and_precedence(self):
        self.decision.update(issues=["UNSUPPORTED_SCOPE"], disposition="UNSUPPORTED")
        self.compare()
        self.report(1, ["witness"], ["COUNTEREXAMPLE"])
        self.decision["disposition"] = "REFUTED"
        self.compare()
        codes = ["CHECKED", "COUNTEREXAMPLE"]
        self.report(1, ["proof", "witness"], codes)
        with self.assertRaisesRegex(ValueError, "incorrect finding summary"):
            self.compare()
        codes.append("PROOF_AND_REFUTATION")
        self.decision["disposition"] = "INVALID"
        self.compare()

    def test_unknown_or_duplicate_reasons_and_candidates(self):
        for codes in (["PASS"], ["OPEN_GOAL", "OPEN_GOAL"], ["TIMEOUT", "OPEN_GOAL"]):
            self.report(1, [], codes)
            with self.assertRaises(ValueError):
                self.compare()
        self.report(1, ["proof", "proof"], ["TIMEOUT"])
        with self.assertRaisesRegex(ValueError, "order or duplicate"):
            self.compare()
