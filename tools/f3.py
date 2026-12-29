"""Check the lowered A5 image and stress typed calls independently of the Rust fixture."""

import json

from tools import a1, a5, native, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.repository import require

PROFILE = "F3/v1"
HEADER = (PROFILE + "\n").encode("ascii")


def inspect(data, rows):
    require(data.startswith(HEADER) and len(data) <= native.MAX_PACKET, "invalid F3 framing")
    entries = json.loads(data[len(HEADER):].decode("ascii"))
    require(HEADER + canonical(entries) == data, "noncanonical F3 image")
    require(type(entries) is list and len(entries) == len(rows) > 0, "incomplete F3 image")
    for entry, source in zip(entries, rows, strict=True):
        require(type(entry) is list and len(entry) == 3 and canonical(entry[:2]) == canonical(source[:2]),
                "changed F3 export")
        ops = entry[2]
        require(type(ops) is list and ops and all(type(op) is list and op and
                all(type(n) is int and n >= 0 for n in op) for op in ops) and ops[-1] == [12],
                "malformed F3 instructions")
    return entries


def mutations(data, rows):
    entries = inspect(data, rows)
    yield HEADER + canonical(entries[:-1])
    yield HEADER + canonical(entries[::-1])
    by_name = {entry[0]: i for i, entry in enumerate(entries)}
    for name, tag, field, new in (
            ("minimum", 6, 1, by_name["ceiling"]),  # a different earlier callee
            ("minimum", 11, 1, 1),                # unit argument marked boolean
            ("below", 1, 1, 0),                   # repeat the left parameter
            ("advance", 7, 1, 3),                 # change a local's type
            ("conditional", 5, 0, 8),             # replace a branch delimiter
            ("offset", 2, 0, 3),                  # subtract instead of add
            ("ceiling", 0, 3, 2**128 - 2)):        # different in-range constant
        op = next(op for op in entries[by_name[name]][2] if op[0] == tag)
        previous = op[field]
        require(new != previous, "ineffective F3 control")
        op[field] = new
        yield HEADER + canonical(entries)
        op[field] = previous


def check_target(work, isolated, rows, data, subject):
    path = work / "scalar.f3"
    image = storage.read_regular(path, native.MAX_PACKET, "F3 image")
    artifact = reference("artifact", image)
    controls = list(mutations(image, rows))
    with phase("f3.mutations", subject=subject, cases=len(controls) + 2):
        try:
            for changed in controls:
                path.write_bytes(changed)
                a1.replay_packet(work, isolated, "A5Replay.lean", data, "F3 target: kernel rejected proof")
            for invalid in (image.replace(HEADER, b"F3/v2\n", 1), image + b" "):
                path.write_bytes(invalid)
                a1.replay_packet(work, isolated, "A5Replay.lean", data, "invalid F3 encoding")
        finally:
            path.write_bytes(image)
    with phase("f3.replay", subject=subject, image=artifact):
        report = a1.replay_packet(work, isolated, "A5Replay.lean", data)
        require(type(report) is dict and set(report) == {"entries", "axioms", "target"}
                and replay.allowed_axioms(report["target"]), "incorrect F3 audit")
        require(storage.read_regular(path, native.MAX_PACKET, "F3 image") == image, "changed F3 image")
        return report, dict(profile=PROFILE, subject=subject, image=artifact,
                            axioms=report.pop("target"), rejected=len(controls) + 2)
