"""Propose F3 arena offsets. Restricted replay fixes the policy and reconstructs D2."""

from copy import deepcopy
import json

from tools import a1, d1, d2, f3, native, replay, storage, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical, reference
from tools.repository import require

MODEL = "F3/slot16-u32/v1"
STRIDE = 16
MAX_OFFSET = (1 << 32) - 1
BUDGET = 208
MODULE = "D4Replay.lean"


def reserve(peaks, budget):
    """Use remaining capacity to check each region before multiplying."""
    require(type(peaks) in (list, tuple) and len(peaks) == 2, "invalid arena peaks")
    operands, frames = peaks
    require(all(type(v) is int and v > 0 for v in (operands, frames, budget)), "invalid arena size")
    require(budget <= MAX_OFFSET and operands <= MAX_OFFSET // STRIDE, "arena offset overflow")
    split = operands * STRIDE
    require(frames <= (MAX_OFFSET - split) // STRIDE, "arena offset overflow")
    total = split + frames * STRIDE
    require(total <= budget, "arena budget exceeded")
    return [split, total]


def propose(peaks):
    require(peaks, "empty D4 table")
    return [[MODEL, BUDGET], [peaks, [reserve(pair, BUDGET) for pair in peaks]]]


def mutations(packet):
    for model, budget in ((MODEL + "-other", BUDGET), (MODEL, BUDGET + STRIDE)):
        yield [[model, budget], packet[1]]
    peaks, layouts = packet[1]
    # Both boundaries are aligned and in range, but one region would be short.
    for field in (0, 1):
        changed = deepcopy(layouts)
        row = max(changed, key=lambda x: x[field])
        row[field] -= STRIDE
        yield [packet[0], [peaks, changed]]
    yield [packet[0], [peaks, layouts[:-1]]]
    # Preserve the total where a different positive partition exists.
    changed = [list(pair) for pair in peaks]
    pair = max(changed, key=sum)
    if pair[0] != pair[1]:
        pair.reverse()
    elif pair[0] > 1:
        pair[0] -= 1
        pair[1] += 1
    else:
        pair[0] += 1
    yield propose(changed)


def excess():
    """A valid load of the first of twelve arguments needs fourteen slots."""
    entry = ["wide", [2] * 13, [[1, 0]]]
    image = [[entry[0], entry[1], [*entry[2], [12]]]]
    return [entry], f3.HEADER + canonical(image)


def exercise(work, stage, build, isolated, rows, lowered, parent, peaks):
    build("D4")
    build("D4Tests")
    stage("D4Replay")
    inputs = {f"lean/{name}.lean": (work / f"{name}.lean").read_bytes()
              for name in ("D4", "D4Tests", "D4Replay")}
    inputs["tools/d4.py"] = (native.ROOT / "tools/d4.py").read_bytes()
    checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
    source, target = work / "expected.json", work / "scalar.f3"
    raw = canonical(rows)
    image = storage.read_regular(target, native.MAX_PACKET, "D4 image")
    require(reference("artifact", image) == lowered["image"]
            and native.read_packet(source, completed=True) == raw, "changed D4 inputs")
    entries = f3.inspect(image, rows)
    require(canonical(d2.propose(entries)) == canonical(peaks), "changed D2 peaks")
    table = propose(peaks)
    packet = canonical(table)
    require(len(packet) <= native.MAX_PACKET, "oversized D4 packet")
    scope = dict(subject=lowered["subject"], image=lowered["image"], entries=len(rows), checker=checker,
                 parent=parent, model=MODEL, budget=BUDGET)

    def reject(data, error="D4 resources: kernel rejected proof"):
        a1.replay_packet(work, isolated, MODULE, data, error)

    with phase("d4.controls", **scope):
        reject(packet + b" ", "noncanonical D4 packet")
        for changed in mutations(table):
            reject(canonical(changed))
        try:
            d2.substitute(entries)
            require(d2.propose(entries) == peaks and f3.HEADER + canonical(entries) != image,
                    "ineffective D4 image control")
            target.write_bytes(f3.HEADER + canonical(entries))
            reject(packet)
            # Establish the exact D2 claim first, so that a bad program or
            # wrong image cannot masquerade as an over-budget rejection.
            wide, over = excess()
            claims = d2.propose(f3.inspect(over, wide))
            require(claims == [[1, 13]], "changed D4 excess control")
            source.write_bytes(canonical(wide))
            target.write_bytes(over)
            d1.audit(a1.replay_packet(work, isolated, "D2Replay.lean", canonical(claims)), claims)
            reject(canonical([[MODEL, BUDGET], [claims, [[16, 224]]]]))
        finally:
            target.write_bytes(image)
            source.write_bytes(raw)
    with phase("d4.replay", **scope):
        report = a1.replay_packet(work, isolated, MODULE, packet)
        d1.audit(report, table)
    require(storage.read_regular(target, native.MAX_PACKET, "D4 image") == image
            and native.read_packet(source, completed=True) == raw, "changed D4 inputs")
    for key, data in inputs.items():
        require(storage.read_regular(native.ROOT / key, len(data), "D4 checker") == data, "changed D4 checker")
    records = [dict(name=row[0], operands=counts[0], live_frames=counts[1], frame_start=split, arena_bytes=end)
               for row, counts, (split, end) in zip(rows, peaks, table[1][1], strict=True)]
    print("D4 resources " + json.dumps(dict(profile="D4/v1", **scope, bounds=records, axioms=report["axioms"]),
                                      sort_keys=True), flush=True)


def validate(observed):
    require({"d4.controls", "d4.replay", "d2.replay"} <= observed.keys(), "missing arena measurement")
    base, scope = observed["d2.replay"], observed["d4.controls"]
    require(type(base) is dict and set(base) == {"checker", "subject", "image", "entries"}
            and type(scope) is dict and trust.identity(scope.get("checker"))
            and trust.identity(base.get("checker")) and scope["checker"] != base["checker"]
            and type(base.get("entries")) is int and base["entries"] > 0
            and trust.identity(base.get("subject")), "invalid D4 measurement")
    image = base["image"]
    require(type(image) is dict and set(image) == {"kind", "revision", "sha256", "bytes"}
            and image["kind"] == "artifact" and type(image["revision"]) is int and image["revision"] == 1
            and trust.identity(image["sha256"]) and type(image["bytes"]) is int
            and 0 < image["bytes"] <= native.MAX_PACKET, "invalid D4 image reference")
    expected = dict(base, checker=scope["checker"], parent=base["checker"], model=MODEL, budget=BUDGET)
    require(comparable(expected) == comparable(scope) == comparable(observed["d4.replay"]),
            "arena measurement scope changed")
