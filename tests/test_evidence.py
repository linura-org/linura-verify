"""Byte vectors and adverse cases for S0.2. Findings in these tests are simulated."""

from copy import deepcopy
import unittest

from evidence import (MAX_OBJECT, MAX_RECORD, ROOT, VECTORS, canonical, check_chain,
                      check_plan, decode, reference, scan)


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
    return reference(kind, f"sample/{kind}/{label}\n".encode("ascii"))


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
        decision["findings"].append(dict(row, reasons=[reason]))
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


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.request, self.graph, self.bundle, self.decision = records()

    def compare(self):
        self.decision["bundle"] = reference("bundle", canonical(self.bundle))
        check_chain(self.request, self.graph, self.bundle, self.decision)

    def report(self, index, kinds, codes):
        self.bundle["submissions"][index]["candidates"] = [candidate(kind) for kind in kinds]
        self.decision["findings"][index]["reasons"] = codes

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
        with self.assertRaisesRegex(ValueError, "incorrect gap"):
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
        with self.assertRaisesRegex(ValueError, "incorrect conflict marker"):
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
