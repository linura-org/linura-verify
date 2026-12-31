"""Revalidate a modeled F6 call against a consumer-owned load window, offline."""

from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import f5, f6, native, object_relocation as obj, release_coverage, replay, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402


@dataclass(frozen=True)
class Request:
    entry: str
    base: int
    left: int
    right: int
    action: str = "interpret"


@dataclass(frozen=True)
class Observation:
    scope: str
    epoch: int
    issued: int
    now: int
    expires: int
    available: int | None


def objects(entry, image):
    """Relocate a pointer in a separate vector. The leaf itself stays intact."""
    parent = f5.encode(f6.leaf(entry))
    relation = trust.digest(canonical(dict(abi=f6.ABI, parent=trust.digest(parent),
                                           leaf=trust.digest(image))))
    leaf = obj.object_manifest(entry, image, relation, exports=(entry,))
    patch = dict(offset=0, symbol=entry, target_root=leaf["object_sha256"])
    vector = obj.object_manifest("vector", bytes(8), trust.digest(b"F6/vector/v1"),
                                 relocations=(patch,))
    return vector, leaf


def review(request, checker, inventory):
    """Reconstruct pins solely from the reviewed checkout and consumer inputs."""
    require(type(request) is Request and type(request.entry) is str and request.entry in f6.ENTRIES
            and type(request.action) is str and request.action == "interpret"
            and all(type(x) is int and 0 <= x < 256 for x in (request.left, request.right))
            and trust.identity(checker) and trust.identity(inventory), "unsupported F6 use request")
    data = f6.lower(f6.leaf(request.entry))
    require(type(request.base) is int and obj.MIN_LOAD <= request.base <= obj.MAX_LOAD - 16 - len(data)
            and request.base % obj.LOAD_ALIGNMENT == 0, "invalid F6 vector address")
    reviewed = objects(request.entry, data)
    manifest = obj.manifest_root(reviewed, entry=request.entry, load_base=request.base)
    pins = dict(expected_manifest_root=manifest,
                expected_roots=tuple(row["object_sha256"] for row in reviewed),
                expected_relations=tuple(row["relation"] for row in reviewed))
    context = dict(profile="F6/vector/v1", target=f6.ABI, checker=checker, inventory=inventory,
                   toolchain=native.lean_pin()[:2], manifest=manifest, action=request.action,
                   operands=[request.left, request.right])
    return trust.digest(canonical(context)), data, pins


def live(snapshot, scope, size):
    return (type(snapshot) is Observation and trust.identity(snapshot.scope) and snapshot.scope == scope
            and all(type(n) is int and 0 <= n <= trust.MAX_EPOCH
                    for n in (snapshot.epoch, snapshot.issued, snapshot.now, snapshot.expires))
            and snapshot.epoch > 0 and snapshot.issued <= snapshot.now < snapshot.expires
            and type(snapshot.available) is int and size <= snapshot.available <= obj.MAX_IMAGE_BYTES)


def history(request, linked, *, checker, inventory):
    """Check all bytes and recover the relocated entry without a platform observation."""
    scope, data, pins = review(request, checker, inventory)
    summary = obj.load(linked, **pins)
    raw = linked["image"]
    address = int.from_bytes(raw[:8], "little")
    require(address == request.base + 16 == linked["symbols"][request.entry]
            and raw[8:16] == bytes(8) and raw[16:] == data, "wrong F6 vector or leaf")
    return dict(scope=scope, address=address, size=len(raw), digest=summary["image_sha256"])


def simulate(approved, request, checked, current, linked, *, checker, inventory):
    """Rebuild at use. Missing premises withhold a result. Invalid records fail closed."""
    if type(request) is not Request or type(approved) is not Request or approved != request:
        return None
    # Dataclass equality alone equates booleans with the integers zero and one.
    scope, data, _ = review(approved, checker, inventory)
    load = history(request, linked, checker=checker, inventory=inventory)
    if (scope != load["scope"] or not live(checked, scope, load["size"])
            or not live(current, scope, load["size"]) or checked.epoch != current.epoch
            or checked.now > current.now or checked.issued > current.issued):
        return None
    return f6.interpret(f6.decode(data), request.left, request.right)


def campaign(images, checker):
    """The full build supplies the actual positive images after isolated F6 replay."""
    inventory, pending = release_coverage.inventory()
    require(tuple(images) == f6.ENTRIES, "incomplete F6 matrix")
    records = {}
    for entry in f6.ENTRIES:
        request = Request(entry, 0x4000, 255, 1)
        linked = obj.link(objects(entry, images[entry]), entry=entry, load_base=request.base)
        args = dict(checker=checker, inventory=inventory)
        original = history(request, linked, **args)
        before = Observation(original["scope"], 7, 9, 10, 20, 32)
        after = replace(before, issued=11, now=11, available=30)
        stable = simulate(request, request, before, before, linked, **args)
        now = simulate(request, request, before, after, linked, **args)
        expected = {"add": (0, 1, 37), "sub": (254, 0, 37), "wrap": (0, 0, 37)}[entry]
        require(stable == expected and now == (None if entry == "sub" else expected),
                "ineffective F6 window withdrawal")
        records[entry] = dict(original, stable=stable, current=now,
                              qualification="INCONCLUSIVE", pending=list(pending))
    # Rebuild in reverse order with no current observations or retained link.
    for entry in reversed(f6.ENTRIES):
        linked = obj.link(objects(entry, images[entry]), entry=entry, load_base=0x4000)
        again = history(Request(entry, 0x4000, 255, 1), linked, **args)
        require(all(records[entry][k] == v for k, v in again.items()), "F6 replay changed")
    return records


if __name__ == "__main__":
    digest = replay.identity(f6.checker_inputs(native.ROOT))
    candidates = {entry: f6.lower(f6.leaf(entry)) for entry in f6.ENTRIES}
    print(json.dumps(dict(diagnostic_only=True, profiles=campaign(candidates, digest)), sort_keys=True))
