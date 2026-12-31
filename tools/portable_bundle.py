"""S0.2 transport diagnostics. The envelope never supplies a replay result."""

from hashlib import sha256
import json
import re

from tools import evidence
from tools.repository import require, unique_object

FORMAT = "linura-verify.portable-bundle/v1"
MAX_BYTES = evidence.MAX_RECORD
MAX_EXTENSIONS = 32
REVISIONS = (1, 2)
REPLAY = "x-replay-required"


def _bounded(value, remaining=MAX_BYTES, depth=0):
    """Count even shared subtrees per occurrence before passing them to json.dumps."""
    require(remaining > 0, "bundle exceeds portable limit")
    if type(value) in (dict, list):
        require(depth < 12, "bundle too deep")
        # Delimiters, commas and (for objects) colons.
        remaining -= 2 + max(0, len(value) - 1)
        if type(value) is dict:
            remaining -= len(value)
            for key, item in value.items():
                require(type(key) is str, "non-string bundle key")
                remaining = _bounded(key, remaining, depth + 1)
                remaining = _bounded(item, remaining, depth + 1)
        else:
            for item in value:
                remaining = _bounded(item, remaining, depth + 1)
    elif type(value) is str:
        require(len(value) <= 128 and value.isascii() and all(32 <= ord(ch) <= 126 for ch in value),
                "invalid bundle string")
        remaining -= 2 + len(value) + value.count('"') + value.count("\\")
    elif type(value) is int:
        require(0 <= value <= evidence.MAX_OBJECT, "invalid bundle integer")
        remaining -= len(str(value))
    elif value is None or type(value) is bool:
        remaining -= 5 if value is False else 4
    else:
        raise ValueError("invalid bundle value")
    require(remaining >= 0, "bundle exceeds portable limit")
    return remaining


def _validate_extension(item):
    require(type(item) is dict and set(item) == {"name", "critical", "value"}, "invalid bundle extension")
    name = item["name"]
    require(type(name) is str and re.fullmatch(r"x-[a-z][a-z0-9-]{0,61}", name),
            "invalid bundle extension name")
    require(type(item["critical"]) is bool, "invalid bundle extension criticality")
    if name == REPLAY:
        require(item["critical"] and item["value"] is True, "invalid replay requirement")
    else:
        require(not item["critical"], "unknown critical bundle extension")


def _validate(value):
    require(type(value) is dict and set(value) in (
        {"format", "revision", "body", "extensions"},
        {"format", "revision", "body", "extensions", "migration"},
    ), "invalid bundle envelope")
    require(value["format"] == FORMAT, "unknown bundle format")
    revision = value["revision"]
    require(type(revision) is int and revision in REVISIONS, "unsupported bundle revision")
    require(type(value["body"]) is dict, "bundle body must be an object")
    extensions = value["extensions"]
    require(type(extensions) is list and len(extensions) <= MAX_EXTENSIONS, "invalid bundle extensions")
    names = []
    for item in extensions:
        _validate_extension(item)
        names.append(item["name"])
    require(names == sorted(set(names)), "unordered or duplicate bundle extensions")
    if revision == 1:
        require("migration" not in value, "unexpected migration record")
    else:
        migration = value.get("migration")
        require(type(migration) is dict and set(migration) == {"from", "to", "replay_required"},
                "invalid migration record")
        require(type(migration["from"]) is int and migration["from"] == 1
                and type(migration["to"]) is int and migration["to"] == 2
                and migration["replay_required"] is True, "unsupported migration")
    return value


def encode(body, *, revision=1, extensions=(), migration=None):
    require(type(extensions) in (list, tuple) and len(extensions) <= MAX_EXTENSIONS, "invalid bundle extensions")
    value = {"format": FORMAT, "revision": revision, "body": body, "extensions": list(extensions)}
    if migration is not None:
        value["migration"] = migration
    _bounded(value, MAX_BYTES - 1)  # Final LF.
    _validate(value)
    return evidence.canonical(value)


def decode(data, *, supported=REVISIONS):
    require(type(supported) in (tuple, list, set, frozenset) and 0 < len(supported) <= len(REVISIONS)
            and all(type(n) is int and n in REVISIONS for n in supported)
            and len(set(supported)) == len(supported), "invalid supported revisions")
    require(type(data) is bytes and 0 < len(data) <= MAX_BYTES, "invalid bundle bytes")
    evidence.scan(data)
    value = json.loads(data, object_pairs_hook=unique_object, parse_int=evidence.integer,
                       parse_float=evidence.reject_number, parse_constant=evidence.reject_number)
    require(evidence.canonical(value) == data, "noncanonical bundle")
    _validate(value)
    require(value["revision"] in supported, "unsupported bundle revision")
    return value


def body_digest(data):
    """Diagnostic raw digest only. Evidence links use evidence.reference."""
    return sha256(evidence.canonical(decode(data)["body"])).hexdigest()


def migrate(data, *, target_revision=2):
    require(type(target_revision) is int and target_revision == 2, "unsupported migration target")
    bundle = decode(data, supported=(1,))
    return encode(bundle["body"], revision=2, extensions=bundle["extensions"],
                  migration={"from": 1, "to": 2, "replay_required": True})


def replay_required(before, after):
    """A negative answer only means no additional trigger from this transport."""
    old, new = decode(before), decode(after)
    return (old["revision"] != new["revision"] or "migration" in new
            or any(item["critical"] for value in (old, new) for item in value["extensions"])
            or evidence.canonical(old["body"]) != evidence.canonical(new["body"]))


def pack(data, *, extensions=()):
    """Wrap one exact v1 candidate bundle, leaving request, graph and verdict outside."""
    require(type(data) is bytes, "expected bundle bytes")
    body = evidence.decode(data)
    require(body["kind"] == "bundle", "expected v1 candidate bundle")
    return encode(body, extensions=extensions)


def compare(original, migrated, *, request, graph, bundle, decision):
    """Compare with independent canonical v1 records. Return no decision or authorization."""
    require(type(migrated) is bytes and migrate(original) == migrated, "migration changed")
    recovered = evidence.canonical(decode(migrated, supported=(2,))["body"])
    require(all(type(data) is bytes for data in (request, graph, bundle, decision)) and recovered == bundle,
            "different candidate bundle")
    records = []
    for kind, data in (("request", request), ("graph", graph), ("bundle", recovered), ("decision", decision)):
        record = evidence.decode(data)
        require(record["kind"] == kind, "wrong v1 record")
        records.append(record)
    evidence.check_chain(*records)
