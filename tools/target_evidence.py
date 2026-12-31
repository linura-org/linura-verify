"""Consumer-side comparison of independently collected target observations.

The protocol binds observations to exact inputs and requires independent target
and host identities.  It produces a diagnostic only; it cannot qualify a
platform or authenticate the claimed provenance by itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

FORMAT = "linura-verify.target-observation/v1"
MAX_RECORD = 1 << 20
MAX_TEXT = 512
HEX = set("0123456789abcdef")


def _fail(message: str) -> None:
    raise ValueError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _identity(value: Any, label: str) -> str:
    if type(value) is not str or len(value) != 64 or set(value) - HEX:
        _fail(f"invalid {label} identity")
    return value


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def observation(*, target_id: str, host_id: str, kind: str, runtime: str, revision: str,
                artifact: str, workload: str, contract: str, result: str):
    """Construct one exact observation record; callers still need provenance."""
    for value, label in ((target_id, "target"), (host_id, "host"), (revision, "revision"),
                         (artifact, "artifact"), (workload, "workload"), (contract, "contract")):
        _identity(value, label)
    if kind not in ("physical", "simulation") or type(runtime) is not str or not runtime:
        _fail("invalid target runtime")
    if type(result) is not str or not result.strip() or len(result) > MAX_TEXT:
        _fail("invalid target result")
    return {"format": FORMAT, "target": {"id": target_id, "kind": kind, "runtime": runtime},
            "host": host_id, "revision": revision, "artifact": artifact, "workload": workload,
            "contract": contract, "result": result}


def decode(data: bytes) -> dict[str, Any]:
    if type(data) is not bytes or not 0 < len(data) <= MAX_RECORD or not data.endswith(b"\n"):
        _fail("invalid observation record")
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid observation JSON") from exc
    if type(value) is not dict or canonical(value) != data:
        _fail("noncanonical observation")
    required = {"format", "target", "host", "revision", "artifact", "workload", "contract", "result"}
    if set(value) != required or value["format"] != FORMAT or type(value["target"]) is not dict:
        _fail("invalid observation fields")
    target = value["target"]
    if set(target) != {"id", "kind", "runtime"}:
        _fail("invalid target provenance")
    return observation(target_id=target["id"], host_id=value["host"], kind=target["kind"],
                       runtime=target["runtime"], revision=value["revision"],
                       artifact=value["artifact"], workload=value["workload"],
                       contract=value["contract"], result=value["result"])


def read(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        _fail("observation is not a regular file")
    return decode(path.read_bytes())


def compare(first: dict[str, Any], second: dict[str, Any], *, revision: str, artifact: str,
            workload: str, contract: str) -> dict[str, Any]:
    """Compare two complete records under consumer-selected pins."""
    first, second = decode(canonical(first)), decode(canonical(second))
    pins = ((revision, "revision"), (artifact, "artifact"), (workload, "workload"), (contract, "contract"))
    for value, label in pins:
        _identity(value, label)
    if first["target"]["id"] == second["target"]["id"]:
        _fail("target identities are not independent")
    if first["host"] == second["host"]:
        _fail("host identities are not independent")
    gaps = []
    for side, record in (("first", first), ("second", second)):
        for expected, field in pins:
            if record[field] != expected:
                gaps.append({"side": side, "field": field})
    if first["result"] != second["result"]:
        gaps.append({"field": "result", "first": digest(first["result"].encode()),
                     "second": digest(second["result"].encode())})
    return {"format": "linura-verify.target-comparison/v1", "diagnostic_only": True,
            "qualification": "INCONCLUSIVE", "revision": revision, "artifact": artifact,
            "workload": workload, "contract": contract, "targets": [first["target"]["id"], second["target"]["id"]],
            "hosts": [first["host"], second["host"]], "match": not gaps, "gaps": gaps}


def workload_pin(path: Path) -> str:
    if not path.is_file() or path.is_symlink():
        _fail("workload is not a regular file")
    return digest(path.read_bytes())


def main(argv=None):
    parser = argparse.ArgumentParser(description="compare two independent target observations")
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--workload-file", type=Path, required=True)
    parser.add_argument("--contract", required=True)
    args = parser.parse_args(argv)
    result = compare(read(args.first), read(args.second), revision=args.revision, artifact=args.artifact,
                     workload=workload_pin(args.workload_file), contract=args.contract)
    print(canonical(result).decode(), end="")
    return 5


if __name__ == "__main__":
    raise SystemExit(main())
