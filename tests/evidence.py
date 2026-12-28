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
        return shape(value, SCHEMA["$defs"][rule["$ref"].removeprefix("#/$defs/")])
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
    elif rule.get("type") == "integer":
        require(type(value) is int and rule["minimum"] <= value <= rule["maximum"], "invalid int")
    elif rule.get("type") == "string":
        require(isinstance(value, str) and len(value) <= rule["maxLength"]
                and re.fullmatch(rule["pattern"], value), "invalid string")


def check_refs(value):
    if isinstance(value, list):
        for item in value:
            check_refs(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, dict) and "sha256" in item:
                allowed = ("proof", "witness") if key == "payload" else (key,)
                require(item["kind"] in allowed, "incorrect reference kind")
            else:
                check_refs(item)


def decode(data):
    scan(data)
    value = json.loads(data, object_pairs_hook=unique_object, parse_int=integer,
                       parse_float=reject_number, parse_constant=reject_number)
    require(canonical(value) == data, "noncanonical record")
    shape(value, SCHEMA)
    check_refs(value)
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


def check_chain(request, graph, bundle, decision):
    """Compare a submitted bundle and report to fixture inputs supplied separately."""
    for record, kind in zip((request, graph, bundle, decision),
                            ("request", "graph", "bundle", "decision"), strict=True):
        require(decode(canonical(record))["kind"] == kind, "wrong record")
    for parent, children in ((request, (graph, bundle, decision)),
                             (graph, (bundle, decision)), (bundle, (decision,))):
        expected = reference(parent["kind"], canonical(parent))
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
        payloads = [candidate["payload"] for candidate in row["candidates"]]
        ordered([(obj["kind"], obj["sha256"]) for obj in payloads])
        kinds = {obj["kind"] for obj in payloads}
        codes = result["reasons"]
        ordered(codes)
        claim = key(row)
        gap = "MISSING_BRIDGE" if row["claim"] == "B" else "OPEN_GOAL"
        gaps = {"MISSING_BRIDGE", "OPEN_GOAL"}.intersection(codes)
        require(gaps == (set() if kinds else {gap}), "incorrect gap")
        if "CHECKED" in codes:
            require("proof" in kinds, "no proof candidate")
            proved.add(claim)
        if "COUNTEREXAMPLE" in codes:
            require("witness" in kinds, "no witness candidate")
            refuted.add(claim)
        require(("PROOF_AND_REFUTATION" in codes) == (claim in proved and claim in refuted),
                "incorrect conflict marker")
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
