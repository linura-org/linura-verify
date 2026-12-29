"""J10 development reader for a stable, private consumer directory on Linux."""

from tools import evidence, storage, trust
from tools.repository import require

RECORDS = ("request", "graph", "bundle", "decision")


def preflight(records, references):
    """Freeze a bounded plan before touching the store. J9 checks its meaning."""
    require(type(records) is tuple and len(records) == len(RECORDS), "expected four records")
    require(all(type(raw) is bytes and 0 < len(raw) <= evidence.MAX_RECORD for raw in records),
            "invalid record size")
    plan = []

    def inventory():
        for kind, raw in zip(RECORDS, records, strict=True):
            yield evidence.reference(kind, raw)
        keys = set()
        for ref in references:
            require(len(plan) < evidence.MAX_COUNT - len(RECORDS), "inventory limit")
            require(type(ref) is dict, "invalid reference")
            evidence.shape(ref, evidence.SCHEMA["$defs"]["ref"])
            require(ref["kind"] not in RECORDS, "metadata in external inventory")
            key = ref["kind"], ref["revision"], ref["sha256"]
            require(key not in keys, "duplicate or conflicting object")
            # The shared inventory check must accept the entry before we
            # retain it or advance a potentially lazy source.
            yield ref
            keys.add(key)
            plan.append(ref.copy())

    evidence.check_inventory(inventory())
    return plan


def read_snapshot(root, records, references):
    """Return all verified bytes in plan order, or fail without a partial result."""
    plan = preflight(records, references)
    directory = storage.directory(root)
    return tuple(read_object(directory, ref) for ref in plan)


def read_object(directory, ref):
    """Resolve a preflighted, typed reference in the consumer's private directory."""
    require(trust.identity(ref["sha256"]) and type(ref["bytes"]) is int
            and 0 < ref["bytes"] <= evidence.MAX_OBJECT, "invalid object path or size")
    raw = storage.read_regular(directory / ref["sha256"], ref["bytes"], "external object")
    require(len(raw) == ref["bytes"], "wrong object length")
    require(evidence.reference(ref["kind"], raw) == ref, "wrong object identity")
    return raw
