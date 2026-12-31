"""P0 body, edge and call-site inventory for the A6 profile and modeled A7 ticks."""

from copy import deepcopy
from hashlib import sha256
import json

from tools import a4, a5, a6, a6_checks, evidence, native, r0, replay, trust
from tools.benchmark import phase
from tools.repository import require

PHASE = "a6.control_flow"
LOOP = {"fault": "fault", "leave": "return", "back": "tick"}
TAGS = {a5.PUSH: "literal", a5.LOAD: "slot", a5.ADD: "add", a5.SUB: "sub",
        a5.GREATER: "gt", a5.SELECT: "select", a5.CALL: "call"}


def source_parts(row):
    """Split only the original return guards. Nested conditional expressions stay lazy."""
    sites = {tuple(site["span"]): site["callee"] for site in row["calls"]}

    def term(expr):
        callee = sites[tuple(expr[2:4])] if expr[0] == "call" else None
        return expr[0], callee, [term(child) for child in a5.children(expr)]

    parts = [("I", term(value), None) for _, value in row["bindings"]]
    tail = row["result"]
    for _ in row["guards"]:
        require(tail[0] == "select", "missing early return")
        _, test, value, tail = tail
        parts.append(("G", term(test), term(value)))
    return [*parts, ("R", term(tail), None)]


def compiled_parts(program, row):
    """Recover the same regions from the checked A6 postfix program."""
    def term(ops):
        stack = []
        for op in ops:
            kind = TAGS[op[0]]
            callee = None
            if kind == "call":
                callee, signature, _, _ = program[op[1]]
                count = len(signature) - 1
            elif kind in ("literal", "slot"):
                count = 0
            else:
                count = 3 if kind == "select" else 2
            start = len(stack) - count
            require(start >= 0, "missing flow operands")
            stack[start:] = [(kind, callee, stack[start:])]
        require(len(stack) == 1, "wrong flow result count")
        return stack[0]

    _, _, steps, tail = row
    parts = [("G", term(a), term(b)) if tag == a6.GUARD else ("I", term(a), None)
             for tag, a, b in steps]
    return [*parts, ("R", term(tail), None)]


def graph(parts):
    """Construct continuation edges backwards, evaluating arguments left to right."""
    blocks = {"return": {}, "fault": {}}

    def emit(expr, key, successor):
        kind, callee, children = expr
        if kind == "select":
            cond, yes, no = children
            targets = {"true": emit(yes, key + ".1", successor),
                       "false": emit(no, key + ".2", successor)}
            blocks[key] = dict(op=kind, edges=targets)
            return emit(cond, key + ".0", key)
        edges = {"normal": successor}
        if kind in ("add", "sub", "call"):
            edges["fault"] = "fault"
        blocks[key] = dict(op=kind, edges=edges)
        if kind == "call":
            # Entry and both continuations belong to this particular site.
            blocks[key]["callee"] = callee
        first = key
        for i in reversed(range(len(children))):
            first = emit(children[i], f"{key}.{i}", first)
        return first

    entry = "return"
    for i in reversed(range(len(parts))):
        kind, expr, arm = parts[i]
        key = str(i)
        if kind == "G":
            yes = emit(arm, key + ".value", "return")
            blocks[key] = dict(op="guard", edges={"true": yes, "false": entry})
            entry = emit(expr, key + ".test", key)
        else:
            entry = emit(expr, key, entry)
    return dict(entry=entry, blocks=blocks, shape="".join(p[0] for p in parts))


def inventory(plan, *, compiled):
    bodies = {}
    for row in plan["program"]:
        name = row[0]
        parts = compiled_parts(plan["program"], row) if compiled else source_parts(plan["functions"][name])
        bodies[name] = graph(parts)
    roots = plan["roots"]
    closure = {root: [plan["order"][i] for i in plan["reachable"][root]] for root in roots}
    return dict(subject=sha256(evidence.canonical(plan)).hexdigest(), roots=roots,
                reachable=closure, bodies=bodies, loop=dict(LOOP))


def derive(files, roots):
    return inventory(a6.extract(files, roots), compiled=False)


def verify(files, roots, claimed):
    # The caller supplies its required roots independently of the reported inventory.
    plan = a6.extract(files, roots)
    expected = inventory(plan, compiled=True)
    require(evidence.canonical(claimed) == evidence.canonical(expected),
            "incomplete or redirected control flow")
    return expected


def transfers():
    # A7.drain 7, fill 240, faulty update and faulty guard respectively.
    return ["E" + "B" * 255, "B" * 240 + "E" * 16,
            "B" * 254 + "FE", "FE" + "B" * 254]


def compare(report, order, output):
    lines = [name + " " + report["bodies"][name]["shape"] for name in order]
    require(report["loop"] == dict(fault="fault", leave="return", back="tick"),
            "incorrect loop transfer targets")
    require(output == ("\n".join([*lines, "FEB", *transfers()]) + "\n").encode("ascii"),
            "A6 block shapes or A7 transfers disagree")


def controls(files):
    roots = ["linked", "guarded"]
    report = derive(files, roots)
    require("tick" in report["bodies"] and "tick" not in report["reachable"]["linked"],
            "disconnected body lost")
    missing, redirected, disconnected, wrong_root, continuation = [deepcopy(report) for _ in range(5)]
    blocks = missing["bodies"]["guarded"]["blocks"]
    del next(b for b in blocks.values() if b.get("op") == "add")["edges"]["fault"]
    redirected["loop"]["leave"] = "tick"
    del disconnected["bodies"]["tick"]
    wrong_root["roots"] = ["linked"]
    calls = continuation["bodies"]["linked"]["blocks"]
    next(b for b in calls.values() if b.get("callee") == "advance")["edges"]["normal"] = "return"
    for bad in (missing, redirected, disconnected, wrong_root, continuation):
        try:
            verify(files, roots, bad)
        except ValueError:
            continue
        raise ValueError("accepted an incomplete control graph")
    broken = files["lib.rs"].replace(b"clamp(advance(", b"clamp(unresolved(")
    try:
        derive({"lib.rs": broken}, roots)
    except r0.SourceError as exc:
        require(exc.kind == "UNSUPPORTED" and exc.offset == broken.index(b"unresolved"),
                "unresolved call lost its diagnostic")
    else:
        raise ValueError("accepted an unresolved call")


def measurement(report, subject, loops):
    blocks = [b for body in report["bodies"].values() for b in body["blocks"].values()]
    sources = {path: (native.ROOT / path).read_bytes() for path in
               ("tools/flow_coverage.py", "lean/FlowCoverage.lean", "lean/FlowCoverageTests.lean")}
    return dict(subject=subject, loops=loops, checker=replay.identity(sources),
                graph=sha256(evidence.canonical(report)).hexdigest(),
                bodies=len(report["bodies"]), blocks=len(blocks),
                calls=sum("callee" in b for b in blocks), states=1024, refusals=6)


def exercise(work, stage, build, execute, plan, subject, loops):
    with phase(PHASE) as details:
        files = a4.read_crate(native.ROOT / "profiles/a6")
        roots = list(a6_checks.SPEC)
        require(plan == a6.extract(files, roots), "changed A6 source plan")
        report = verify(files, roots, inventory(plan, compiled=False))
        build("FlowCoverage")
        path = work / "expected.json"
        data = evidence.canonical(plan["program"])
        require(path.read_bytes() == data, "stale A6 program")
        output = execute(stage("FlowCoverageTests"), cwd=work, limit=65536)
        compare(report, plan["order"], output)
        require(path.read_bytes() == data, "changed A6 program")
        controls(files)
        details.update(measurement(report, subject, loops))
        print("Control flow " + json.dumps(details, sort_keys=True), flush=True)


def validate(observed):
    for parent in ("a6.replay", "a7.proofs"):
        row = observed.get(parent)
        require(type(row) is dict and trust.identity(row.get("subject")),
                "missing control-flow parent")
    files = a4.read_crate(native.ROOT / "profiles/a6")
    report = derive(files, list(a6_checks.SPEC))
    expected = measurement(report, observed["a6.replay"]["subject"], observed["a7.proofs"]["subject"])
    require(evidence.canonical(observed.get(PHASE)) == evidence.canonical(expected),
            "incomplete control-flow measurement")


if __name__ == "__main__":
    sources = a4.read_crate(native.ROOT / "profiles/a6")
    print(json.dumps(verify(sources, ["linked"], derive(sources, ["linked"])), indent=2))
