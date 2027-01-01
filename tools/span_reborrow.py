"""A scoped chain of immutable subloans over the SharedViews registry."""

from itertools import product

from tools import a1, a4, evidence, native, replay, reborrow_source_map, shared_views
from tools.benchmark import phase
from tools.repository import require

MODEL = (*shared_views.MODEL[:-1], "SpanReborrow", "SpanReborrowTests")
PHASES = ("reborrow.model", "reborrow.rust", "reborrow.controls")
COUNT = 15170

# Preserve the compiler sites and error inventory of the flat controls.
START = """mod views;
pub fn check() {
    let mut owner = vec![42u8, 99];
    let parent = views::acquire(&owner, 0, 1).unwrap();
    let child = parent.subloan(1, 0).unwrap();
    let _ = parent.read(0);
"""
CONTROLS = {
    "valid": START + """    child.release();
    parent.release();
    views::update(&mut owner, 1, 7);
}""",
    "E0502": START + """    views::update(&mut owner, 1, 7);
    child.release();
}""",
    "E0505": START + """    parent.release();
    child.release();
}""",
    "E0382": START + """    child.release();
    let _ = child.read(0);
}""",
    "E0515": """mod views;
pub fn escape(owner: &[u8]) -> views::Loan<'_> {
    let parent = views::acquire(owner, 0, 1).unwrap();
    parent.subloan(0, 1).unwrap()
}""",
}


def cases():
    for n in range(5):
        for a, b, c, d in product(range(n+2), repeat=4):
            for i in range(n+2):
                yield n, a, b, c, d, 0, d, i
            if a+b <= n and c+d <= b:
                for e, f in product(range(d+2), repeat=2):
                    if (e, f) != (0, d):
                        for i in range(d+2):
                            yield n, a, b, c, d, e, f, i


def oracle(n, a, b, c, d, e, f, i):
    require(all(type(v) is int and 0 <= v <= 255 for v in (n, a, b, c, d, e, f, i))
            and n <= 4, "bad subloan case")
    owner = bytearray(3 + 19*j for j in range(n))

    def select(data, offset, length):
        if data is None or offset + length > len(data):
            return None
        return data[offset:offset+length]

    def probe(view):
        if view is None:
            return bytes((0, 0))
        return bytes((1, 0)) if i >= len(view) else bytes((2, view[i]))

    parent = select(owner, a, b)
    child = select(parent, c, d)
    grand = select(child, e, f)
    expected = b"".join(map(probe, (parent, child, grand, child, child, parent)))
    if i < n:
        owner[i] = 249
    return expected + bytes([i < n]) + owner


def corpus():
    inputs, expected = bytearray(), bytearray()
    for case in cases():
        inputs.extend(case)
        expected.extend(oracle(*case))
    require(len(inputs) == COUNT*8 and max(len(inputs), len(expected)) <= native.MAX_PACKET,
            "incomplete subloan corpus")
    return bytes(inputs), bytes(expected)


def sources(root):
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    for path in ("tools/a1.py", "tools/a4.py", "tools/native.py", "tools/shared_views.py",
                 "tools/span_reborrow.py", "tools/reborrow_source_map.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    flat = a4.read_crate(native.ROOT / "profiles/borrow")
    files = a4.read_crate(native.ROOT / "profiles/reborrow")
    require(set(flat) == set(shared_views.RUST) and set(files) == {"corpus.rs"}, "changed subloan inventory")
    reborrow_source_map.map_source("profiles/borrow/views.rs", flat["views.rs"])
    reborrow_source_map.project(files["corpus.rs"])
    inputs.update({"views.rs": flat["views.rs"], "corpus.rs": files["corpus.rs"]})
    inputs["context"] = evidence.canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return inputs


def measurement(inputs, data, expected):
    return dict(subject=replay.identity(inputs), batch=replay.identity(dict(cases=data, expected=expected)),
                trials=COUNT, controls=list(CONTROLS))


def validate(observed):
    expected = evidence.canonical(measurement(sources(native.ROOT), *corpus()))
    require(all(evidence.canonical(observed.get(name)) == expected for name in PHASES),
            "incomplete subloan observations")


def exercise(compiler, root, work, run, env):
    work.mkdir()
    inputs = sources(root)
    data, expected = corpus()
    details = measurement(inputs, data, expected)
    path = work / "subloans.bin"
    path.write_bytes(data)
    with phase(PHASES[0], **details):
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        for module in MODEL[:-1]:
            build(module)
        actual = execute(stage(MODEL[-1]), cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == data, "subloan model disagreement")
        require(all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"] for m in MODEL),
                "changed subloan model")
    with phase(PHASES[1], **details):
        unit = work / "views.rs"
        unit.write_bytes(inputs["views.rs"])
        lines = inputs["corpus.rs"].decode("ascii").split("\n")
        debug, optimized = a1.rust_outputs(run, work, lines, len(expected))
        require(debug == optimized == expected and path.read_bytes() == data, "subloan Rust disagreement")
    with phase(PHASES[2], **details):
        shared_views.compile_controls(work, env, CONTROLS)
    require(unit.read_bytes() == inputs["views.rs"] and (work / "__driver.rs").read_bytes() == inputs["corpus.rs"]
            and inputs == sources(native.ROOT), "changed subloan inputs")
    from tools import view_program
    view_program.exercise(inputs, details, work, stage, execute, run, env)
    reborrow_source_map.exercise(inputs, data, expected, work, stage, execute, run)
    print(f"Checked {COUNT} scoped subloan cases and parent lifetime controls.", flush=True)
