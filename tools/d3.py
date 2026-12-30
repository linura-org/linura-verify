"""Bind A6 guards, the complete F3 rendering and D1/D2 bounds in a single replay."""

from copy import deepcopy
import json

from tools import a1, a5, a6, d1, d2, f3, native, replay, storage, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical, reference
from tools.repository import require

MODULE = "D3Replay.lean"
METRICS = ("work", "frames", "operands", "live_frames")


def propose(entries):
    return [[charges, peaks] for charges, peaks in zip(d1.propose(entries), d2.propose(entries), strict=True)]


def packet(rows, bounds):
    data = canonical(dict(program=rows, bounds=bounds))
    require(len(data) <= native.MAX_PACKET, "oversized D3 packet")
    return data


def substitutions(rows, entries):
    """Choose one two-parameter comparison that directly guards a return."""
    for i, (_, signature, steps, tail) in enumerate(rows):
        if len(steps) != 1 or steps[0][0] != a6.GUARD:
            continue
        _, test, arm = steps[0]
        if (len(test) != 3 or test[2] != [a5.GREATER] or test[0] == test[1]
                or any(op[0] != a5.LOAD for op in test[:2])):
            continue
        require(entries[i][2][:4] == [*test, [a5.SELECT]], "changed F3 comparison")
        # A final conditional has the same rendering and bounds but a different A6 table.
        alternate = rows.copy()
        alternate[i] = [rows[i][0], signature, [], [*test, *arm, *tail, [a5.SELECT]]]
        # Swapping the loads changes the predicate without changing any bounds.
        changed = deepcopy(entries)
        ops = changed[i][2]
        ops[0], ops[1] = ops[1], ops[0]
        return alternate, changed
    raise ValueError("missing D3 comparison control")


def exercise(work, stage, build, isolated, rows, guarded):
    build("D3")
    build("D3Tests")
    stage("D3Replay")
    inputs = {f"lean/{name}.lean": (work / f"{name}.lean").read_bytes()
              for name in ("D1", "D2", "D3", "D3Tests", "D3Replay")}
    for path in ("tools/d1.py", "tools/d2.py", "tools/d3.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    checker = replay.identity(dict(inputs, parent=guarded["checker"].encode("ascii")))
    path = work / "guarded.f3"
    image = storage.read_regular(path, native.MAX_PACKET, "D3 image")
    require(reference("artifact", image) == guarded["image"]
            and native.read_packet(work / "expected.json", completed=True) == canonical(rows),
            "changed guarded source or image")
    entries = f3.inspect(image, rows)
    scope = dict(subject=guarded["subject"], image=guarded["image"], entries=len(rows), checker=checker)
    bounds = propose(entries)
    accepted = packet(rows, bounds)

    def reject(data, error="D3 resources: kernel rejected proof"):
        a1.replay_packet(work, isolated, MODULE, data, error)

    with phase("d3.controls", **scope):
        reject(accepted + b" ", "noncanonical D3 packet")
        reject(packet(rows, bounds[:-1]))
        # Understate work and live frame slots separately.
        for pair, component in ((0, 0), (1, 1)):
            altered = deepcopy(bounds)
            largest = max(altered, key=lambda row: row[pair][component])
            largest[pair][component] -= 1
            reject(packet(rows, altered))
        alternate, changed = substitutions(rows, entries)
        reject(packet(alternate, bounds))
        require(propose(changed) == bounds and changed != entries, "ineffective D3 control")
        try:
            path.write_bytes(f3.HEADER + canonical(changed))
            reject(accepted)
        finally:
            path.write_bytes(image)
    with phase("d3.replay", **scope):
        report = a1.replay_packet(work, isolated, MODULE, accepted)
        d1.audit(report, bounds)
    require(storage.read_regular(path, native.MAX_PACKET, "D3 image") == image
            and native.read_packet(work / "expected.json", completed=True) == canonical(rows), "changed D3 inputs")
    for key, raw in inputs.items():
        require(storage.read_regular(native.ROOT / key, len(raw), "D3 checker") == raw, "changed D3 checker")
    records = [dict(name=row[0], **dict(zip(METRICS, charges + peaks, strict=True)))
               for row, (charges, peaks) in zip(rows, bounds, strict=True)]
    print("D3 resources " + json.dumps(dict(profile="D3/v1", **scope, bounds=records, axioms=report["axioms"]),
                                      sort_keys=True), flush=True)


def validate(observed):
    require({"d3.controls", "d3.replay"} <= observed.keys(), "missing guarded resource checks")
    scope = observed["d3.controls"]
    require(type(scope) is dict and set(scope) == {"checker", "subject", "image", "entries"}
            and trust.identity(scope["checker"]) and trust.identity(scope["subject"])
            and type(scope["entries"]) is int and scope["entries"] > 0, "invalid guarded resource scope")
    image = scope["image"]
    require(type(image) is dict and set(image) == {"kind", "revision", "sha256", "bytes"}
            and image["kind"] == "artifact" and type(image["revision"]) is int and image["revision"] == 1
            and trust.identity(image["sha256"]) and type(image["bytes"]) is int
            and 0 < image["bytes"] <= native.MAX_PACKET, "invalid guarded image reference")
    expected = dict(observed["a6.replay"], checker=scope["checker"])
    require(comparable(scope) == comparable(observed["d3.replay"]) == comparable(expected)
            and scope["subject"] == observed["a6.corpus"]["subject"],
            "guarded resource measurement scope changed")
