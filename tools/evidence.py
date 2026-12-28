"""Canonical v1 metadata and cross-record checks. Callers must establish proof outcomes."""

from hashlib import sha256
import json
from pathlib import Path
import re

from tools.replay import summarize
from tools.repository import read_json, require, scan_json, unique_object

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = read_json(ROOT / "contracts/evidence-v1.schema.json")
REGISTRY = read_json(ROOT / "contracts/claims.json")
MAX_RECORD = 1 << 20
MAX_OBJECT = 1 << 24
MAX_COUNT = 4096
MAX_TOTAL = 1 << 26


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def reference(kind, data):
    require(0 < len(data) <= MAX_OBJECT, "object size")
    header = "\0".join(("linura-verify", kind, "1", str(len(data)), "")).encode("ascii")
    return {"kind": kind, "revision": 1, "bytes": len(data),
            "sha256": sha256(header + data).hexdigest()}


def scan(data):
    """Bound structure before json.loads. Only two escapes have a canonical spelling."""
    require(len(data) <= MAX_RECORD and data.endswith(b"\n"), "record size or terminator")
    scan_json(data[:-1], max_depth=12, max_string=128, ascii_only=True)


def integer(token):
    require(len(token) <= 8 and token.isdecimal() and int(token) <= MAX_OBJECT, "bad integer")
    return int(token)


def reject_number(_):
    raise ValueError("noninteger")


def shape(value, rule):
    """Exercise only the keywords used by this fixed schema, offline."""
    if rule is False:
        raise ValueError("forbidden property")
    if "$ref" in rule:
        # Draft 2020-12 applies sibling constraints as well as the referenced rule.
        shape(value, SCHEMA["$defs"][rule["$ref"].removeprefix("#/$defs/")])
    if "oneOf" in rule:
        matches = 0
        for option in rule["oneOf"]:
            try:
                shape(value, option)
            except ValueError:
                continue
            matches += 1
        require(matches == 1, "expected one matching shape")
    if "const" in rule:
        require(type(value) is type(rule["const"]) and value == rule["const"], "wrong constant")
    if "enum" in rule:
        require(value in rule["enum"], "unknown member")
    if "properties" in rule:
        require(isinstance(value, dict), "expected record")
        require(set(rule.get("required", [])) <= value.keys(), "missing field")
        for key, item in value.items():
            shape(item, rule["properties"].get(key, rule.get("additionalProperties", {})))
    elif rule.get("type") == "array":
        require(isinstance(value, list) and rule.get("minItems", 0) <= len(value) <= rule["maxItems"],
                "invalid array")
        for item in value:
            shape(item, rule["items"])
    elif "maximum" in rule:
        require(type(value) is int and rule.get("minimum", 0) <= value <= rule["maximum"],
                "invalid int")
    elif rule.get("type") == "string":
        require(isinstance(value, str) and len(value) <= rule["maxLength"]
                and re.fullmatch(rule["pattern"], value), "invalid string")


def references(value):
    if isinstance(value, list):
        for item in value:
            yield from references(item)
    elif isinstance(value, dict):
        if "sha256" in value:
            yield value
        else:
            for item in value.values():
                yield from references(item)


def check_inventory(refs):
    """Bound the declared inventory before fetching any external objects."""
    lengths = {}
    total = 0
    for ref in refs:
        identity = ref["kind"], ref["revision"], ref["sha256"]
        size = ref["bytes"]
        if identity in lengths:
            require(lengths[identity] == size, "conflicting lengths")
            continue
        total += size
        require(len(lengths) < MAX_COUNT and total <= MAX_TOTAL, "inventory limit")
        lengths[identity] = size
    return total


def decode(data):
    scan(data)
    value = json.loads(data, object_pairs_hook=unique_object, parse_int=integer,
                       parse_float=reject_number, parse_constant=reject_number)
    require(canonical(value) == data, "noncanonical record")
    shape(value, SCHEMA)
    return value


def ordered(values):
    require(values == sorted(set(values)), "order or duplicate")


def key(row):
    return row["target"], row["claim"]


def obligations(request):
    """Derive mandatory roots per configuration in canonical key order."""
    targets = [row["target"] for row in request["targets"]]
    ordered(targets)
    profiles = REGISTRY["profiles"]
    claims = dict(profiles["M0"]["claims"])
    claims.update(profiles[request["profile"]]["claims"])
    for target in targets:
        for claim in sorted(claims):
            assumptions = list(profiles["M0"]["assumes"])
            if claim == "B":
                assumptions.extend(profiles["R0"]["assumes"])
            yield dict(target=target, claim=claim, requires=sorted(claims[claim]),
                       assumptions=sorted(assumptions))


def check_plan(request, graph):
    expected = list(obligations(request))
    require([key(row) for row in graph["nodes"]] == list(map(key, expected)), "incorrect roots")
    for row, node in zip(graph["nodes"], expected, strict=True):
        require(row["requires"] == node["requires"], "incorrect dependencies")
        require(row["assumptions"] == node["assumptions"], "incorrect assumptions")
    return list(map(key, expected))


def reasons(claim, outcomes):
    codes = set(outcomes)
    if not codes:
        codes.add("MISSING_BRIDGE" if claim == "B" else "OPEN_GOAL")
    if {"CHECKED", "COUNTEREXAMPLE"} <= codes:
        codes.add("PROOF_AND_REFUTATION")
    return sorted(codes)


def check_finding(row, result):
    payloads = [candidate["payload"] for candidate in row["candidates"]]
    ordered([(obj["kind"], obj["sha256"]) for obj in payloads])
    outcomes = result["outcomes"]
    require(len(payloads) == len(outcomes), "candidate count mismatch")
    for payload, outcome in zip(payloads, outcomes, strict=True):
        if outcome == "CHECKED":
            require(payload["kind"] == "proof", "no proof candidate")
        if outcome == "COUNTEREXAMPLE":
            require(payload["kind"] == "witness", "no witness candidate")

    expected = reasons(row["claim"], outcomes)
    require(result["reasons"] == expected, "incorrect finding summary")
    return set(expected)


def record_ref(kind, record):
    data = canonical(record)
    require(decode(data)["kind"] == kind, "wrong record")
    return reference(kind, data)


def derive_decision(request, graph, bundle, *, audit, findings, issues):
    """Check the complete metadata chain before returning any disposition.

    The caller supplies the outcomes of fresh replay. These checks alone
    establish metadata consistency, never the truth of a proposition.
    """
    req = record_ref("request", request)
    plan = record_ref("graph", graph)
    submission = record_ref("bundle", bundle)
    require(graph["request"] == bundle["request"] == req and bundle["graph"] == plan, "stale link")
    fields = SCHEMA["$defs"]["decision"]["properties"]
    shape(findings, fields["findings"])
    shape(issues, fields["issues"])
    keys = check_plan(request, graph)
    for rows in (bundle["submissions"], findings):
        require([key(row) for row in rows] == keys, "incorrect coverage")
    ordered(issues)
    proved, refuted = set(), set()
    reasons = set(issues)
    for row, result in zip(bundle["submissions"], findings, strict=True):
        codes = check_finding(row, result)
        if "CHECKED" in codes:
            proved.add(key(row))
        if "COUNTEREXAMPLE" in codes:
            refuted.add(key(row))
        reasons.update(codes)
    for node in graph["nodes"]:
        if key(node) in proved:
            require(all((node["target"], dep) in proved for dep in node["requires"]), "open premise")
    flags = set()
    if reasons & {"INVALID_EVIDENCE", "POLICY_VIOLATION", "REVOKED_CHECKER"}:
        flags.add("invalid")
    if reasons & {"UNSUPPORTED_FEATURE", "UNSUPPORTED_SCOPE"}:
        flags.add("unsupported")
    if reasons & {"OPEN_GOAL", "MISSING_BRIDGE", "TIMEOUT", "UNRESOLVED_PREMISE", "STALE_TRUST"}:
        flags.add("open")
    decision = dict(kind="decision", revision=1, request=req, graph=plan, bundle=submission,
                    audit=audit, findings=findings, issues=issues,
                    disposition=summarize(set(keys), proved, refuted, flags))
    identity = record_ref("decision", decision)
    # The other three records are already referenced by the decision.
    check_inventory(references([identity, request, graph, bundle, decision]))
    return decision


def check_chain(request, graph, bundle, decision):
    """Compare a reported decision with the consumer's independent derivation."""
    record_ref("decision", decision)
    expected = derive_decision(request, graph, bundle, audit=decision["audit"],
                               findings=decision["findings"], issues=decision["issues"])
    require(all(decision[kind] == expected[kind] for kind in ("request", "graph", "bundle")), "stale link")
    require(decision == expected, "incorrect disposition")
