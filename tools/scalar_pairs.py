"""Cross-check two Rust surface forms against independently specified typed instructions."""

from hashlib import sha256

from tools import a1, a5, a5_checks, a6, execution_traces as traces, native, replay, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

WIDTHS = (8, 16, 32, 64, 128)
TYPES = tuple(f"{sign}{width}" for width in WIDTHS for sign in "ui")
ROOTS = ["shift_" + ty for ty in TYPES]
EXTRA = "unused"
PHASES = ("scalar.inventory", "scalar.linked", "scalar.rust")


def source(early):
    lines = ["pub fn unused() -> u8 { 9u8 }"]
    for ty in TYPES:
        yes, no = f"v + 1{ty}", f"v - 1{ty}"
        body = f"if up {{ return {yes}; }} {no}" if early else f"if up {{ {yes} }} else {{ {no} }}"
        lines.append(f"pub fn shift_{ty}(x: {ty}, up: bool) -> {ty} {{ let v: {ty} = x; {body} }}")
    return ("\n".join(lines)+"\n").encode("ascii")


def reference(name, early):
    # The wire numbers are reviewed independently of the extractor's enums.
    if name == EXTRA:
        literal = [[0, 2, 0, 9]]
        return [name, [2], [], literal] if early else [name, [2], literal]
    tag = ROOTS.index(name) + 2
    signature = [tag, tag, 1]
    local, flag = [[1, 0]], [[1, 2]]
    yes = [[1, 0], [0, tag, 0, 1], [2]]
    no = [[1, 0], [0, tag, 0, 1], [3]]
    if early:
        return [name, signature, [[tag, local, []], [12, flag, yes]], no]
    return [name, signature, local + [[7, tag]] + flag + yes + no + [[5]]]


def check(plan, early):
    order = plan["order"]
    require(order == sorted([*ROOTS, EXTRA]) and plan["roots"] == ROOTS
            and plan["reachable"] == {name: [order.index(name)] for name in ROOTS}
            and canonical(plan["program"]) == canonical([reference(name, early) for name in order]),
            "scalar extraction disagrees with the reviewed template")


def inventory(raw, early):
    profile = a6 if early else a5
    plan = profile.extract({"lib.rs": raw}, ROOTS)
    check(plan, early)
    return plan


def grid(order):
    axes, expected, spec = [], bytearray(), {}
    for name in order:
        if name == EXTRA:
            axes.append([])
            expected.extend(b"9\n")
            spec[name] = ("u8", (), None)
            continue
        ty = TYPES[ROOTS.index(name)]
        width = int(ty[1:])
        low = -(1 << (width-1)) if ty[0] == "i" else 0
        high = low + (1 << width) - 1
        points = list(range(low, high+1)) if width == 8 else sorted({low, low+1, 0, 1, high-1, high})
        axes.append([points, [0, 1]])
        spec[name] = (ty, (ty, "bool"), None)
        for x in points:
            for delta in (-1, 1):
                y = x + delta
                value = "underflow" if y < low else "overflow" if y > high else str(y)
                expected.extend((value+"\n").encode("ascii"))
    return axes, bytes(expected), spec


def validate(observed):
    row = observed.get(PHASES[0])
    _, expected, _ = grid(sorted([*ROOTS, EXTRA]))
    require(type(row) is dict and trust.identity(row.get("subject"))
            and comparable(row) == comparable(dict(subject=row["subject"], cases=expected.count(b"\n"),
                                                    expected=sha256(expected).hexdigest(), roots=len(ROOTS)))
            and all(comparable(observed.get(name)) == comparable(row) for name in PHASES[1:]),
            "incomplete scalar comparison")


def exercise(work, stage, execute, run, parent):
    names = sorted([*ROOTS, EXTRA])
    axes, expected, spec = grid(names)
    cases = traces.freeze(names, axes, expected)
    module = stage("ScalarPairs")
    sources = {"plain": source(False), "early": source(True)}
    files = {"paired-grid.json": canonical(axes)}
    inputs = dict(sources, parent=parent.encode("ascii"), grid=files["paired-grid.json"],
                  lean=(work / module).read_bytes(), driver=(native.ROOT / "tools/scalar_pairs.py").read_bytes())
    scope = dict(subject=replay.identity(inputs), cases=expected.count(b"\n"),
                 expected=sha256(expected).hexdigest(), roots=len(ROOTS))
    with phase(PHASES[0], **scope):
        for key, raw in sources.items():
            early = key == "early"
            files[key+".json"] = canonical(inventory(raw, early)["program"])
            for old, new in ((b"v + 1u8", b"v - 1u8"), (b"9u8", b"8u8")):
                changed = raw.replace(old, new, 1)
                other = (a6 if early else a5).extract({"lib.rs": changed}, ROOTS)
                try:
                    check(other, early)
                except ValueError:
                    continue
                raise ValueError("missed changed scalar program")
    with phase(PHASES[1], **scope):
        for name, data in files.items():
            (work / name).write_bytes(data)
        linked = execute(module, cwd=work, limit=len(cases) * 2 * 192)
        traces.check("linked source/F3", traces.reference(cases, linked=True), linked)
        require(all((work / name).read_bytes() == data for name, data in files.items()), "grid input drift")
    with phase(PHASES[2], **scope):
        rust = traces.reference(cases, linked=False)
        for key, raw in sources.items():
            folder = work / key
            folder.mkdir()
            path = folder / "lib.rs"
            path.write_bytes(raw)
            lines = a5_checks.driver(names, axes, spec, keyed=True)
            outputs = a1.rust_outputs(run, folder, lines, len(cases) * 128)
            for opt, actual in zip(traces.LEVELS, outputs, strict=True):
                traces.check(f"{key} O{opt}", rust, actual)
                require(path.read_bytes() == raw, "paired Rust source changed")
        require((native.ROOT / "lean" / module).read_bytes() == inputs["lean"]
                and (native.ROOT / "tools/scalar_pairs.py").read_bytes() == inputs["driver"],
                "paired checker changed")
