"""Propose F3 resource ceilings from image bytes. Only kernel replay can establish them."""

import json

from tools import a1, d2, f3, native, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.repository import require


def propose(entries):
    """Scan delimited F3 instructions without expanding the shared call graph."""
    bounds = []
    for _, _, ops in entries:
        require(ops and ops[-1] == [12], "missing F3 return")
        branches = []
        work = slots = 0
        for op in ops[:-1]:
            tag = op[0]
            if tag == 8:  # Else. Save the first arm, then start the second.
                require(op == [8] and branches and len(branches[-1]) == 2, "unexpected F3 else")
                branches[-1] += (work, slots)
                work = slots = 0
            elif tag == 9:
                require(op == [9] and branches and len(branches[-1]) == 4, "unexpected F3 join")
                base_work, base_slots, yes_work, yes_slots = branches.pop()
                work = base_work + max(work, yes_work)
                slots = base_slots + max(slots, yes_slots)
            else:
                require(tag in (0, 1, 2, 3, 4, 5, 6, 7, 10, 11), "unknown F3 instruction")
                work += 1
                slots += int(tag in (6, 7, 11))
                if tag == 5:
                    branches.append((work, slots))
                    work = slots = 0
                elif tag == 6:
                    require(len(op) == 4 and 0 <= op[1] < len(bounds), "unlinked F3 call")
                    costs = bounds[op[1]]
                    work += costs[0]
                    slots += costs[1]
        require(not branches and work > 0, "unfinished F3 block")
        bounds.append([work, slots])
    return bounds


def audit(report, bounds):
    require(type(report) is dict and set(report) == {"bounds", "axioms"}
            and canonical(report["bounds"]) == canonical(bounds) and replay.allowed_axioms(report["axioms"]),
            "wrong resource inventory")


def exercise(work, stage, build, isolated, rows, lowered, parent):
    inputs = {}
    profiles = (("D1", propose, ("work", "frames")), ("D2", d2.propose, ("operands", "live_frames")))
    for kind, proposal, names in profiles:
        build(kind)
        if kind == "D1":
            build("ResourceReplay")
        build(kind + "Tests")
        stage(kind + "Replay")
        for module in ("ResourceReplay", kind, kind + "Tests", kind + "Replay"):
            inputs[f"lean/{module}.lean"] = (work / f"{module}.lean").read_bytes()
        path = f"tools/{kind.lower()}.py"
        inputs[path] = (native.ROOT / path).read_bytes()
        checker, bounds = check_bounds(work, isolated, rows, lowered, parent, inputs, kind, proposal, names)
        if kind == "D2":
            from tools import d4
            d4.exercise(work, stage, build, isolated, rows, lowered, checker, bounds)


def check_bounds(work, isolated, rows, lowered, parent, inputs, kind, proposal, names):
    module = kind + "Replay.lean"
    checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
    path = work / "scalar.f3"
    image = storage.read_regular(path, native.MAX_PACKET, f"{kind} image")
    require(reference("artifact", image) == lowered["image"], f"{kind} target changed")
    require(native.read_packet(work / "expected.json", completed=True) == canonical(rows), f"{kind} source changed")
    entries = f3.inspect(image, rows)
    bounds = proposal(entries)
    packet = canonical(bounds)
    require(len(packet) <= native.MAX_PACKET, f"oversized {kind} bounds")

    def reject(data, error=f"{kind} resources: kernel rejected proof"):
        a1.replay_packet(work, isolated, module, data, error)

    with phase(kind.lower() + ".controls", checker=checker):
        reject(packet + b" ", f"noncanonical {kind} bounds")
        reject(canonical(bounds[:-1]))
        for metric in (0, 1):
            # Test the largest charge. An all-zero metric must also match exactly.
            altered = [pair.copy() for pair in bounds]
            row = max(altered, key=lambda pair: pair[metric])
            row[metric] = row[metric] - 1 if row[metric] else 1
            reject(canonical(altered))
        if kind == "D2":
            cumulative = canonical(propose(entries))
            if cumulative != packet:
                reject(cumulative)
        # An image with identical costs still has to implement the same program.
        try:
            if kind == "D2":
                d2.substitute(entries)
            else:
                entries[0][0] += "_other"
            require(proposal(entries) == bounds and f3.HEADER + canonical(entries) != image,
                    "ineffective resource substitution")
            path.write_bytes(f3.HEADER + canonical(entries))
            reject(packet)
        finally:
            path.write_bytes(image)
    with phase(kind.lower() + ".replay", checker=checker, subject=lowered["subject"],
               image=lowered["image"], entries=len(rows)):
        report = a1.replay_packet(work, isolated, module, packet)
        audit(report, bounds)
    require(storage.read_regular(path, native.MAX_PACKET, f"{kind} image") == image
            and native.read_packet(work / "expected.json", completed=True) == canonical(rows), f"changed {kind} inputs")
    for key, raw in inputs.items():
        require(storage.read_regular(native.ROOT / key, len(raw), f"{kind} checker") == raw, f"changed {kind} checker")
    records = [dict(name=row[0], **dict(zip(names, pair, strict=True)))
               for row, pair in zip(rows, bounds, strict=True)]
    result = dict(profile=kind + "/v1", checker=checker, subject=lowered["subject"], image=lowered["image"],
                  axioms=report["axioms"], entries=records)
    print(kind + " resources " + json.dumps(result, sort_keys=True), flush=True)
    return checker, bounds
