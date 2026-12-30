"""Check the lowered A5 image and stress typed calls independently of the Rust fixture."""

import json

from tools import a1, a5, native, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.repository import require

MODULES = ("A5Scalar", "F3", "A5", "F3Artifact", "A5Codec", "A5Check")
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


def replay_table(work, isolated, rows, data, *, target):
    module = "A5Replay.lean" if target else "A5SourceReplay.lean"
    report = a1.replay_packet(work, isolated, module, data)
    fields = {"entries", "axioms"} | ({"target"} if target else set())
    require(type(report) is dict and set(report) == fields
            and type(report["entries"]) is int and report["entries"] == len(rows)
            and replay.allowed_axioms(report["axioms"])
            and (not target or replay.allowed_axioms(report["target"])), "incorrect scalar audit")
    return report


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
        report = replay_table(work, isolated, rows, data, target=True)
        require(storage.read_regular(path, native.MAX_PACKET, "F3 image") == image, "changed F3 image")
        target = dict(profile=PROFILE, subject=subject, image=artifact,
                      axioms=report["target"], rejected=len(controls) + 2)
        return dict(entries=report["entries"], axioms=report["axioms"]), target


def stress_cases():
    """One mixed, reversed call per arity, plus conflicting faults and skipped branches."""
    code, axes, expected = [], {}, {}
    for n in range(a5.ARITY + 1):
        types = [a5.TYPES[i % len(a5.TYPES)] for i in range(n)]
        args = [f"x{i}" for i in range(n)]
        inputs = [i % (a5.bounds(ty)[1] + 1) for i, ty in enumerate(types)]
        result = types[-1] if n else "()"
        for name, order, body in (
                (f"pick{n}", list(reversed(range(n))), args[-1] if n else "()"),
                (f"call{n}", list(range(n)), f"pick{n}({','.join(reversed(args))})")):
            params = ",".join(f"{args[i]}:{types[i]}" for i in order)
            code.append(f"fn {name}({params})->{result}{{{body}}}")
            axes[name] = [[inputs[i]] for i in order]
            expected[name] = str(inputs[-1] if n else 0)

    extras = {
        "take": ("(x:i8,y:i8)", "x", [[3], [4]], "3"),
        "upper": ("()", "take(127i8+1i8,-128i8-1i8)", [], "overflow"),
        "lower": ("()", "take(-128i8-1i8,127i8+1i8)", [], "underflow"),
        "unused": ("()", "let v:i8=lower();3i8", [], "underflow"),
        "lazy": ("()", "if true{take(3i8,1i8)}else{upper()}", [], "3"),
        "nested": ("()", "let v:i8=lazy();v+take(v+1i8,2i8)", [], "7"),
        "fault": ("()", "take(3i8,upper())", [], "overflow"),
    }
    for name, (params, body, grid, outcome) in extras.items():
        code.append(f"fn {name}{params}->i8{{{body}}}")
        axes[name], expected[name] = grid, outcome
    plan = a5.extract({"lib.rs": "\n".join(code).encode("ascii")}, list(axes))
    order = plan["order"]
    return (plan["program"], [axes[k] for k in order],
            "".join(expected[k] + "\n" for k in order).encode("ascii"))


def exercise_calls(work, execute):
    rows, cases, expected = stress_cases()
    # Separate synthetic data from the reviewed artifact and its replay.
    tests = work / "calls"
    tests.mkdir()
    (tests / "expected.json").write_bytes(canonical(rows))
    (tests / "grids.json").write_bytes(canonical(cases))
    with phase("f3.calls", entries=len(rows), arities=a5.ARITY + 1):
        values = execute(work / "A5Corpus.lean", cwd=tests, limit=len(expected))
        require(values == expected, "F3 call composition disagreement")
        inspect(storage.read_regular(tests / "scalar.f3", native.MAX_PACKET, "F3 calls"), rows)
