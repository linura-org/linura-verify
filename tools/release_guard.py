"""Compose S4 release evidence without turning diagnostics into approval."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

FORMAT = "linura-verify.release-guard/v1"
GATES = ("Soundness regression", "Coverage", "Repeatability", "Containment",
         "Serviceability", "Recovery", "Independence")
HEX = set("0123456789abcdef")
MAX_RECORD = 1 << 20


def _fail(message: str) -> None:
    raise ValueError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def identity(value: Any, label: str) -> str:
    if type(value) is not str or len(value) not in (40, 64) or set(value) - HEX:
        _fail(f"invalid {label} identity")
    return value


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def _digest64(value: Any, label: str) -> str:
    if type(value) is not str or len(value) != 64 or set(value) - HEX:
        _fail(f"invalid {label} digest")
    return value


def decode(data: bytes) -> dict[str, Any]:
    if type(data) is not bytes or not 0 < len(data) <= MAX_RECORD or not data.endswith(b"\n"):
        _fail("invalid release guard record")
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid release guard JSON") from exc
    if type(value) is not dict or canonical(value) != data:
        _fail("noncanonical release guard")
    required = {"format", "revision", "source", "inventory", "gates", "scopes", "platform", "unrelated"}
    if set(value) != required or value["format"] != FORMAT:
        _fail("invalid release guard fields")
    identity(value["revision"], "revision")
    for key in ("source", "inventory"):
        _digest64(value[key], key)
    gates = value["gates"]
    if type(gates) is not dict or set(gates) != set(GATES) or set(gates.values()) != {"pending"}:
        _fail("release gates must remain pending")
    scopes = value["scopes"]
    if type(scopes) is not list or not scopes:
        _fail("missing release scopes")
    seen = set()
    for row in scopes:
        if type(row) is not dict or set(row) != {"scope", "coverage", "gaps"}:
            _fail("invalid coverage scope")
        _digest64(row["scope"], "scope")
        if row["scope"] in seen or row["coverage"] != "INCONCLUSIVE" or type(row["gaps"]) is not int or row["gaps"] < 0:
            _fail("invalid or duplicate coverage scope")
        seen.add(row["scope"])
    platform = value["platform"]
    if type(platform) is not list or not platform:
        _fail("missing platform evidence")
    for row in platform:
        if type(row) is not dict or set(row) != {"scope", "target_report", "action", "withdrawn"}:
            _fail("invalid platform evidence")
        _digest64(row["scope"], "platform scope")
        _digest64(row["target_report"], "target report")
        if row["action"] not in ("simulate", "observe") or type(row["withdrawn"]) is not bool:
            _fail("invalid platform withdrawal")
        if row["action"] == "observe" and row["withdrawn"]:
            _fail("observed platform cannot be withdrawn")
    unrelated = value["unrelated"]
    if type(unrelated) is not dict or set(unrelated) != {"before", "after"}:
        _fail("invalid unrelated profile comparison")
    for side in ("before", "after"):
        rows = unrelated[side]
        if type(rows) is not list:
            _fail("invalid unrelated profile list")
        for row in rows:
            if type(row) is not dict or set(row) != {"profile", "subject", "decision"}:
                _fail("invalid unrelated profile")
            if type(row["profile"]) is not str or not row["profile"]:
                _fail("invalid unrelated profile name")
            _digest64(row["subject"], "unrelated subject")
            _digest64(row["decision"], "unrelated decision")
    return value


def inspect(record: dict[str, Any], *, expected_revision: str, expected_source: str,
            expected_inventory: str) -> dict[str, Any]:
    record = decode(canonical(record))
    identity(expected_revision, "expected revision")
    for value, label in ((expected_source, "expected source"), (expected_inventory, "expected inventory")):
        _digest64(value, label)
    gaps = []
    for field, expected in (("revision", expected_revision), ("source", expected_source), ("inventory", expected_inventory)):
        if record[field] != expected:
            gaps.append({"field": field})
    before = {(r["profile"], r["subject"]): r["decision"] for r in record["unrelated"]["before"]}
    after = {(r["profile"], r["subject"]): r["decision"] for r in record["unrelated"]["after"]}
    if before != after:
        gaps.append({"field": "unrelated", "changed": sorted(set(before) ^ set(after) | {k for k in before.keys() & after.keys() if before[k] != after[k]})})
    return {"format": "linura-verify.release-guard-report/v1", "diagnostic_only": True,
            "qualification": "INCONCLUSIVE", "ready": False, "revision": expected_revision,
            "coverage_scopes": len(record["scopes"]), "platform_cases": len(record["platform"]),
            "gaps": gaps}


def read(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        _fail("release guard is not a regular file")
    return decode(path.read_bytes())


def main(argv=None):
    parser = argparse.ArgumentParser(description="inspect an offline S4 release-gate snapshot")
    parser.add_argument("record", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--inventory", required=True)
    args = parser.parse_args(argv)
    if not args.source.is_file() or args.source.is_symlink():
        raise ValueError("source is not a regular file")
    report = inspect(read(args.record), expected_revision=args.revision, expected_source=digest(args.source.read_bytes()),
                     expected_inventory=args.inventory)
    print(canonical(report).decode(), end="")
    return 5


if __name__ == "__main__":
    raise SystemExit(main())
