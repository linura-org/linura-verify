"""Conformance helpers for metadata fixtures only. No payload decoding or replay."""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples.check_design import summarize  # noqa: E402
from tools.repository import read_json, require, unique_object  # noqa: E402

SCHEMA = read_json(ROOT / "contracts/evidence-v1.schema.json")
REGISTRY = read_json(ROOT / "contracts/claims.json")
VECTORS = ROOT / "contracts/vectors/v1"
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
    depth = 0
    quoted = escaped = False
    length = 0
    for byte in data[:-1]:
        require(32 <= byte <= 126, "non-printable byte")
        if escaped:
            require(byte in b'"\\', "noncanonical escape")
            escaped = False
        elif byte == 34:
            quoted = not quoted
            length = 0
        elif quoted:
            escaped = byte == 92
            length += 1
            require(length <= 128, "string too long")
        elif byte in b"[{":
            depth += 1
            require(depth <= 12, "too deep")
        elif byte in b"]}":
            depth -= 1
            require(depth >= 0, "unexpected closing delimiter")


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


def check_plan(request, graph):
    targets = [row["target"] for row in request["targets"]]
    ordered(targets)
    profiles = REGISTRY["profiles"]
    claims = dict(profiles["M0"]["claims"])
    claims.update(profiles[request["profile"]]["claims"])
    expected = [(name, claim) for name in targets for claim in sorted(claims)]
    require([key(row) for row in graph["nodes"]] == expected, "incorrect roots")
    for row in graph["nodes"]:
        assumptions = list(profiles["M0"]["assumes"])
        if row["claim"] == "B":
            assumptions.extend(profiles["R0"]["assumes"])
        require(row["requires"] == sorted(claims[row["claim"]]), "incorrect dependencies")
        require(row["assumptions"] == sorted(assumptions), "incorrect assumptions")
    return expected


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

    expected = set(outcomes)
    if not outcomes:
        expected.add("MISSING_BRIDGE" if row["claim"] == "B" else "OPEN_GOAL")
    if {"CHECKED", "COUNTEREXAMPLE"} <= expected:
        expected.add("PROOF_AND_REFUTATION")
    require(result["reasons"] == sorted(expected), "incorrect finding summary")
    return expected


def check_chain(request, graph, bundle, decision):
    """Compare a submitted bundle and report to fixture inputs supplied separately."""
    records = request, graph, bundle, decision
    kinds = "request", "graph", "bundle", "decision"
    identities = {}
    for record, kind in zip(records, kinds, strict=True):
        data = canonical(record)
        require(decode(data)["kind"] == kind, "wrong record")
        identities[kind] = reference(kind, data)
    # The other three records are already referenced by the decision.
    check_inventory(references([identities["decision"], *records]))
    for parent, children in ((request, (graph, bundle, decision)),
                             (graph, (bundle, decision)), (bundle, (decision,))):
        expected = identities[parent["kind"]]
        for child in children:
            require(child[parent["kind"]] == expected, "stale link")
    keys = check_plan(request, graph)
    for rows in (bundle["submissions"], decision["findings"]):
        require([key(row) for row in rows] == keys, "incorrect coverage")
    issues = decision["issues"]
    ordered(issues)
    proved, refuted = set(), set()
    reasons = set(issues)
    for row, result in zip(bundle["submissions"], decision["findings"], strict=True):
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
    require(decision["disposition"] == summarize(set(keys), proved, refuted, flags),
            "incorrect disposition")
