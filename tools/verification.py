"""Offline R0 operations. Only replay invokes the consumer on a proof packet."""

from hashlib import sha256
import json
from pathlib import Path
import platform
import re

from tools import evidence, native, r0, repository, source_decision, storage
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
    return validate_snapshot(dict(format=FORMAT, operation="plan", plans=plans))


def replay(packet=None, *, expected_plan=None, store=None, from_store=None):
    """Replay a local packet or stored proof under the current consumer policy."""
    _platform()
    require(packet is None or from_store is None, "multiple packet sources")
    expected = None
    if expected_plan is not None:
        snapshot = inspect_snapshot(expected_plan)
        require(snapshot["operation"] == "plan", "expected a planning snapshot")
        expected = canonical(snapshot["plans"])
    if from_store is not None:
        receipt = Path(from_store).absolute()
        root = storage.directory(receipt.parent)
        saved = inspect_snapshot(receipt)
        require(saved["operation"] == "replay" and receipt.name == storage.manifest_name(canonical(saved)),
                "wrong stored replay identity")
        native.check_expected_plan(saved["plans"], expected)
        expected = canonical(saved["plans"])
        digest = saved["evaluations"][native.ENTRIES[0]]["audit"]["packet"]
        path = root / f"proof-{digest}.json"
    else:
        path = native.PACKET if packet is None else Path(packet).absolute()
    data = native.read_packet(path)
    if from_store is not None:
        _check_packet(saved, data)
    envelope = json.loads(data, object_pairs_hook=repository.unique_object)
    require(type(envelope) is dict and set(envelope) == {"format", "terms"}
            and envelope["format"] == "m0-proof-terms/1" and type(envelope["terms"]) is list,
            "expected a local M0 packet")
    plans, evaluations = native.check("verify-source", packet_path=path, expected_plans=expected, diagnostics=False)
    native.check_expected_plan(plans, expected)
    report = validate_snapshot(dict(format=FORMAT, operation="replay", plans=plans, evaluations=evaluations))
    _check_packet(report, data)
    if from_store is not None:
        require(canonical(report) == canonical(saved), "stored and fresh replay differ")
    if store is not None:
        manifest = canonical(report)
        require(len(manifest) <= evidence.MAX_RECORD, "oversized replay")
        storage.commit(store, data, manifest)
    return report


def _check_packet(report, data):
    digest = sha256(data).hexdigest()
    proof = evidence.reference("proof", data)
    for item in report["evaluations"].values():
        require(item["audit"]["packet"] == digest
                and item["bundle"]["submissions"][0]["candidates"][0]["payload"] == proof,
                "changed proof packet")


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
    source_decision.check_cases(formula["cases"])
    source_decision.check_witnesses(formula["witnesses"])
    require(graph["coverage"] == ref("coverage", r0.LAYERS), "wrong layer coverage")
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
            and audit["open"] == [] and audit["replay"] == source_decision.REPLAY, "wrong audit scope")
    registry = dict(evidence.REGISTRY, assumptions=audit["assumptions"])
    repository.check_profiles(registry)
    require(request["policy"] == ref("policy", registry), "wrong assumption inventory")
    for field in ("packet", "subject", "checker"):
        require(isinstance(audit[field], str) and re.fullmatch(r"[0-9a-f]{64}", audit[field]),
                f"wrong {field} identity")
    require(request["semantics"] == ref("semantics", dict(subject=audit["subject"]))
            and request["trust"] == ref("trust", dict(checker=audit["checker"], axioms=["propext"])),
            "unbound audit")
    source_decision.check_root(audit["root"], entry, formula["cases"])
    candidates = [row["candidates"] for row in bundle["submissions"]]
    require(len(candidates[0]) == 1 and all(group == candidates[0] for group in candidates)
            and candidates[0][0]["checker"] == ref("checker", audit["checker"])
            and candidates[0][0]["origin"] == ref("origin", source_decision.ORIGIN),
            "wrong packet, origin or checker")
    return audit["packet"], candidates[0][0]["payload"]


def validate_snapshot(report):
    """Check the shape and internal links of a diagnostic snapshot. This cannot establish proof validity."""
    try:
        return _validate_snapshot(report)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("malformed snapshot") from exc


def _validate_snapshot(report):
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
    """Read a diagnostic snapshot for inspection or comparison, never as proof."""
    data = storage.read_regular(Path(path).absolute(), evidence.MAX_RECORD, "report")
    require(0 < len(data) <= evidence.MAX_RECORD and data.endswith(b"\n"), "missing or oversized report")
    repository.scan_json(data[:-1], max_depth=16, max_string=1024, ascii_only=True)
    value = json.loads(data, object_pairs_hook=repository.unique_object, parse_int=evidence.integer,
                       parse_float=evidence.reject_number, parse_constant=evidence.reject_number)
    require(canonical(value) == data, "noncanonical report")
    return validate_snapshot(value)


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
            entries[entry]["assumptions"] = result["audit"]["assumptions"]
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
        assumptions = None
        if all(results):
            prior, current = (row["audit"]["assumptions"] for row in results)
            assumptions = sorted(key for key in prior.keys() | current.keys() if prior.get(key) != current.get(key))
        entries[entry] = dict(changed=changed, invalidated=invalidated, evidence_changed=results[0] != results[1],
                              changed_assumptions=assumptions,
                              removed=[x for x in old if x not in new], added=[x for x in new if x not in old])
    return dict(format=FORMAT, operation="diff", entries=entries)


def qualify(packet=None, *, expected_plan=None, from_store=None):
    """Report the local qualification gap. No qualified matrix exists for R0."""
    return qualification_gaps(replay(packet, expected_plan=expected_plan, from_store=from_store))


def qualification_gaps(snapshot):
    """Report unqualified release requirements. Cannot grant qualification."""
    root = native.ROOT

    def read(path):
        return (root / path).read_text(encoding="utf-8")

    matrix = read("docs/qualification.md")
    _, owners = repository.check_mapping(read("ARCHITECTURE.md"), read("ROADMAP.md"), matrix)
    table = matrix.partition("| Release gate |")[2].partition("\n\n")[0]
    gates = re.findall(r"^\| ([A-Z][a-z ]+) \|", table, re.M)
    require(gates and owners, "missing qualification requirements")
    decisions = {entry: evidence.record_ref("decision", row["decision"])
                 for entry, row in snapshot["evaluations"].items()}
    return dict(format=FORMAT, operation="qualify", disposition="INCONCLUSIVE",
                reason="NO_QUALIFIED_MATRIX", replayed=decisions, pending_cases=owners, pending_gates=gates)
