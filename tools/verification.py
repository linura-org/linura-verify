"""Offline R0 operations. Only replay invokes the consumer on a proof packet."""

from hashlib import sha256
import json
from pathlib import Path
import platform
import re

from tools import evidence, native, repository, source_decision
from tools.evidence import canonical
from tools.repository import require
from tools.source_decision import ref

FORMAT = "linura-verify.local/v1"
STATUS = {"INVALID": 2, "REFUTED": 3, "UNSUPPORTED": 4, "INCONCLUSIVE": 5, "ACCEPTED": 0}


def _platform():
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise NotImplementedError("unsupported replay host")


def plan():
    """Plan without accessing a packet or extracting Lean."""
    _platform()
    plans, evaluations = native.check("plan-source", diagnostics=False)
    require(evaluations is None, "unexpected replay during planning")
    return _validated(dict(format=FORMAT, operation="plan", plans=plans))


def replay(packet=None):
    """Import a local development packet for this run only. Never install a copy."""
    _platform()
    path = native.PACKET if packet is None else Path(packet).absolute()
    data = native.read_packet(path)
    envelope = json.loads(data, object_pairs_hook=repository.unique_object)
    require(type(envelope) is dict and set(envelope) == {"format", "terms"}
            and envelope["format"] == "m0-proof-terms/1" and type(envelope["terms"]) is list,
            "expected a local M0 packet")
    plans, evaluations = native.check("verify-source", packet_path=path, diagnostics=False)
    report = _validated(dict(format=FORMAT, operation="replay", plans=plans, evaluations=evaluations))
    for item in evaluations.values():
        require(item["audit"]["packet"] == sha256(data).hexdigest()
                and item["bundle"]["submissions"][0]["candidates"][0]["payload"] == evidence.reference("proof", data),
                "changed proof packet")
    return report


def _check_plan(entry, item):
    require(set(item) == {"request", "graph", "statements"}, "wrong plan fields")
    request, graph, statements = item["request"], item["graph"], item["statements"]
    identity = evidence.record_ref("request", request)
    evidence.record_ref("graph", graph)
    require(request["entry"] == entry and request["profile"] == "R0"
            and [row["target"] for row in request["targets"]] == [native.HOST], "wrong scope")
    require(graph["request"] == identity, "stale request")
    keys = evidence.check_plan(request, graph)
    require(set(statements) == {label for _, label in keys}, "missing or extra statements")
    formula = {name: statements["F"][name] for name in ("profile", "spec", "witnesses", "cases")}
    require(formula["spec"] == f"Fixtures.{entry}" and formula["profile"] == "arithmetic/v1"
            and ref("contract", formula) == request["contract"], "wrong contract")
    for node in graph["nodes"]:
        row = {key: node[key] for key in ("target", "claim", "requires", "assumptions")}
        expected = source_decision.projection(entry, identity, row, formula)
        require(expected == statements[row["claim"]] and ref("statement", expected) == node["statement"],
                "wrong statement")
    return request, graph, formula


def _check_result(entry, item, request, graph, formula):
    require(set(item) == {"bundle", "audit", "decision"}, "wrong result fields")
    audit, decision, bundle = item["audit"], item["decision"], item["bundle"]
    evidence.check_chain(request, graph, bundle, decision)
    require(decision["disposition"] == "ACCEPTED" and decision["audit"] == ref("audit", audit),
            "inconsistent evaluation")
    require(set(audit) == {"subject", "packet", "root", "checker", "assumptions", "replay", "target", "mode", "open"}
            and audit["mode"] == "experimental" and audit["target"] == native.HOST
            and audit["open"] == [] and audit["replay"] == "make verify-source", "wrong audit scope")
    require(request["semantics"] == ref("semantics", dict(subject=audit["subject"]))
            and request["trust"] == ref("trust", dict(checker=audit["checker"], axioms=["propext"])),
            "unbound audit")
    source_decision.check_root(audit["root"], entry, formula["cases"])
    candidates = [row["candidates"] for row in bundle["submissions"]]
    require(len(candidates[0]) == 1 and all(group == candidates[0] for group in candidates)
            and candidates[0][0]["checker"] == ref("checker", audit["checker"]), "wrong packet or checker")
    return audit["packet"], candidates[0][0]["payload"]


def _validated(report):
    """Check the shape and internal links of a diagnostic snapshot. This cannot establish proof validity."""
    kind = report["operation"]
    require(report["format"] == FORMAT and kind in ("plan", "replay"), "unknown snapshot format")
    fields = {"format", "operation", "plans"}
    if kind == "replay":
        fields.add("evaluations")
        require(set(report["evaluations"]) == set(native.ENTRIES), "incomplete replay")
    require(set(report) == fields and set(report["plans"]) == set(native.ENTRIES), "incomplete snapshot")
    contexts = []
    for entry in native.ENTRIES:
        request, graph, formula = _check_plan(entry, report["plans"][entry])
        context = [request[key] for key in ("semantics", "targets", "trust", "policy")]
        context.append(graph["coverage"])
        if kind == "replay":
            context.extend(_check_result(entry, report["evaluations"][entry], request, graph, formula))
        contexts.append(canonical(context))
    require(len(set(contexts)) == 1, "mixed replay contexts")
    return report


def inspect_snapshot(path):
    """Read a diagnostic plan or replay for explanation and comparison only."""
    data = native.read_regular(Path(path).absolute(), evidence.MAX_RECORD, "report")
    require(0 < len(data) <= evidence.MAX_RECORD and data.endswith(b"\n"), "missing or oversized report")
    repository.scan_json(data[:-1], max_depth=16, max_string=1024, ascii_only=True)
    value = json.loads(data, object_pairs_hook=repository.unique_object, parse_int=evidence.integer,
                       parse_float=evidence.reject_number, parse_constant=evidence.reject_number)
    require(canonical(value) == data, "noncanonical report")
    try:
        return _validated(value)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("malformed snapshot") from exc


def explain(path):
    """Describe the recorded obligations and dependencies without replaying evidence."""
    snapshot = inspect_snapshot(path)
    entries = {}
    for entry, item in snapshot["plans"].items():
        rows = []
        result = snapshot.get("evaluations", {}).get(entry)
        for i, node in enumerate(item["graph"]["nodes"]):
            statement = item["statements"][node["claim"]]
            reasons = result["decision"]["findings"][i]["reasons"] if result else ["PLANNED"]
            rows.append(dict(claim=node["claim"], field=statement["field"], requires=node["requires"],
                             assumptions=node["assumptions"], reasons=reasons))
        entries[entry] = dict(claims=rows, cases=item["statements"]["F"]["cases"])
        if result:
            entries[entry]["root"] = result["audit"]["root"]
            entries[entry]["packet"] = result["audit"]["packet"]
    return dict(format=FORMAT, operation="explain", source=snapshot["operation"], entries=entries)


def diff(before, after):
    """Compare two local snapshots. Every statement binds the complete request."""
    left, right = inspect_snapshot(before), inspect_snapshot(after)
    entries = {}
    for entry in native.ENTRIES:
        a, b = (snapshot["plans"][entry] for snapshot in (left, right))
        changed = sorted(k for k in a["request"] if a["request"][k] != b["request"][k])
        if a["graph"]["coverage"] != b["graph"]["coverage"]:
            changed.append("coverage")
        invalidated = [x["claim"] for x, y in zip(a["graph"]["nodes"], b["graph"]["nodes"], strict=True)
                       if x["statement"] != y["statement"]]
        old, new = (item["statements"]["F"]["cases"] for item in (a, b))
        results = [snapshot.get("evaluations", {}).get(entry) for snapshot in (left, right)]
        entries[entry] = dict(changed=changed, invalidated=invalidated, evidence_changed=results[0] != results[1],
                              removed=[x for x in old if x not in new], added=[x for x in new if x not in old])
    return dict(format=FORMAT, operation="diff", entries=entries)


def qualify(packet=None):
    """Report the local qualification gap. No qualified matrix exists for R0."""
    snapshot = replay(packet)
    root = native.ROOT
    def read(path):
        return (root / path).read_text(encoding="utf-8")

    matrix = read("docs/qualification.md")
    _, owners = repository.check_mapping(read("ARCHITECTURE.md"), read("ROADMAP.md"), matrix)
    gates = re.findall(r"^\| ([A-Z][a-z ]+) \|", matrix.split("| Release gate |", 1)[1], re.M)
    require(gates and owners, "missing qualification requirements")
    decisions = {entry: evidence.record_ref("decision", row["decision"])
                 for entry, row in snapshot["evaluations"].items()}
    return dict(format=FORMAT, operation="qualify", disposition="INCONCLUSIVE",
                reason="NO_QUALIFIED_MATRIX", replayed=decisions, pending_cases=owners, pending_gates=gates)
