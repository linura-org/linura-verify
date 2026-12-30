"""Bounded portable bundle evolution with explicit replay invalidation.

This module is a diagnostic transport experiment. It does not validate the
meaning of the body and never turns migration into proof or deployment
authority.
"""

from hashlib import sha256
import json

FORMAT = "linura-verify.portable-bundle/v1"
MAX_BYTES = 1 << 20
MAX_EXTENSIONS = 32
KNOWN_CRITICAL = {"x-replay-required"}


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _fail(message):
    raise ValueError(message)


def _validate_extension(item):
    if type(item) is not dict or set(item) != {"name", "critical", "value"}:
        _fail("invalid bundle extension")
    name = item["name"]
    if type(name) is not str or not name.startswith("x-") or len(name) > 64:
        _fail("invalid bundle extension name")
    if type(item["critical"]) is not bool:
        _fail("invalid bundle extension criticality")
    if item["critical"] and name not in KNOWN_CRITICAL:
        _fail("unknown critical bundle extension")
    if type(item["value"]) not in (str, int, bool, type(None), list, dict):
        _fail("invalid bundle extension value")


def _validate(value, supported):
    if type(value) is not dict or set(value) not in (
        {"format", "revision", "body", "extensions"},
        {"format", "revision", "body", "extensions", "migration"},
    ):
        _fail("invalid bundle envelope")
    if value["format"] != FORMAT:
        _fail("unknown bundle format")
    revision = value["revision"]
    if type(revision) is not int or revision < 1:
        _fail("invalid bundle revision")
    if revision not in supported:
        _fail("unsupported bundle revision")
    if type(value["body"]) is not dict:
        _fail("bundle body must be an object")
    extensions = value["extensions"]
    if type(extensions) is not list or len(extensions) > MAX_EXTENSIONS:
        _fail("invalid bundle extensions")
    names = []
    for item in extensions:
        _validate_extension(item)
        names.append(item["name"])
    if names != sorted(set(names)):
        _fail("unordered or duplicate bundle extensions")
    if revision == 1 and "migration" in value:
        _fail("unexpected migration record")
    if revision == 2:
        migration = value.get("migration")
        if type(migration) is not dict or set(migration) != {"from", "to", "replay_required"}:
            _fail("invalid migration record")
        if migration != {"from": 1, "to": 2, "replay_required": True}:
            _fail("unsupported migration")
    return value


def encode(body, *, revision=1, extensions=(), migration=None):
    value = {"format": FORMAT, "revision": revision, "body": body,
             "extensions": list(extensions)}
    if migration is not None:
        value["migration"] = migration
    _validate(value, {1, 2})
    data = canonical(value)
    if len(data) > MAX_BYTES:
        _fail("bundle exceeds portable limit")
    return data


def decode(data, *, supported=(1, 2)):
    if type(data) is not bytes or len(data) == 0 or len(data) > MAX_BYTES:
        _fail("invalid bundle bytes")
    if not data.endswith(b"\n"):
        _fail("bundle must end with one LF")
    try:
        value = json.loads(data, object_pairs_hook=_unique, parse_float=_reject_number,
                           parse_constant=_reject_number)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("invalid bundle JSON") from exc
    if canonical(value) != data:
        _fail("noncanonical bundle")
    return _validate(value, set(supported))


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            _fail("duplicate bundle key")
        value[key] = item
    return value


def _reject_number(_):
    _fail("noninteger bundle number")


def body_digest(data):
    bundle = decode(data)
    return sha256(canonical(bundle["body"])).hexdigest()


def migrate(data, *, target_revision=2):
    bundle = decode(data, supported=(1,))
    if target_revision != 2:
        _fail("unsupported migration target")
    migrated = {"format": FORMAT, "revision": 2, "body": bundle["body"],
                "extensions": bundle["extensions"],
                "migration": {"from": 1, "to": 2, "replay_required": True}}
    return encode(migrated["body"], revision=2, extensions=migrated["extensions"],
                  migration=migrated["migration"])


def replay_required(before, after):
    old, new = decode(before), decode(after)
    return old["revision"] != new["revision"] or body_digest(before) != body_digest(after)
