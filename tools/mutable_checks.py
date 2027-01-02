"""Mutable lease histories with independent Rust split and Lean registry replays."""

from tools import (a1, a4, evidence, mutable_source_map, mutable_views as model,
                   native, replay, shared_views)
from tools.benchmark import phase
from tools.repository import require

MODEL = (*shared_views.MODEL[:-1], "MutableViews", "MutableViewsTests")
PHASES = ("mutable.model", "mutable.rust", "mutable.controls")

# Preserve the pinned compiler sites from the shared-view controls. Keep
# the empty lease live across a proposed whole-owner read or move.
START = """mod views;
pub fn check() {
    let mut owner = vec![42u8, 99];
    let (a, b) = views::pair(&mut owner, (0, 2), (1, 0));
    a.unwrap().release();
    let empty = b.unwrap();
"""
CONTROLS = {
    "valid": START + """    empty.release();
    owner[0] = 9;
}""",
    "E0502": START + """    let _ = owner[0];
    empty.release();
}""",
    "E0505": START + """    drop(owner);
    empty.release();
}""",
    "E0382": START + """    empty.release();
    let _ = empty.read(0);
}""",
    "E0515": """mod views;
pub fn escape<'a>() -> views::Lease<'a> {
    let mut owner = [1u8];
    views::pair(&mut owner, (0, 1), (0, 0)).0.unwrap()
}""",
}


def observe(n, a, b, c, d, i, order):
    owner = model.initial(7, [3 + 19*j for j in range(n)])
    first, owner = model.acquire(owner, a, b)
    second, owner = model.acquire(owner, c, d)
    out = bytearray()

    def probe(key):
        value = model.read(owner, key, i)
        out.extend((0, 0) if key is None else (1, 0) if value is None else (2, value))

    probe(first)
    probe(second)
    for key, value in ((first, 201), (second, 202)):
        changed = model.write(owner, key, i, value)
        out.append(changed is not None)
        if changed is not None:
            owner = changed
        probe(first)
        probe(second)
    leaving, survivor = (second, first) if order else (first, second)
    if leaving is not None:
        owner = model.release(owner, leaving)
    probe(survivor)
    if survivor is not None:
        require(model.update(owner, 0, 1) is None and model.close(owner) is None, "lost lease exclusion")
        owner = model.release(owner, survivor)
    out.extend(owner.data)
    changed = model.update(owner, i, 249)
    out.append(changed is not None)
    if changed is not None:
        owner = changed
    out.extend(owner.data)
    require(model.close(owner) is not None, "leaked mutable lease")
    return bytes(out)


def corpus():
    inputs, expected = bytearray(), bytearray()
    for case in shared_views.cases():
        inputs.extend(case)
        expected.extend(observe(*case))
    require(len(inputs) == shared_views.TRIALS*7 and max(len(inputs), len(expected)) <= native.MAX_PACKET,
            "incomplete mutable lease corpus")
    return bytes(inputs), bytes(expected)


def sources(root):
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    for path in ("tools/a1.py", "tools/a4.py", "tools/native.py", "tools/shared_views.py",
                 "tools/mutable_views.py", "tools/mutable_checks.py", "tools/pair_program.py", "tools/r0.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    files = a4.read_crate(native.ROOT / "profiles/mutable")
    require(set(files) == {"views.rs", "corpus.rs"}, "changed mutable fixture inventory")
    source_map = mutable_source_map.map_source("profiles/mutable/views.rs", files["views.rs"])
    inputs.update(files)
    inputs["tools/mutable_source_map.py"] = (native.ROOT / "tools/mutable_source_map.py").read_bytes()
    inputs["mutable_source_map"] = evidence.canonical(source_map)
    inputs["context"] = evidence.canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return inputs


def measurement(inputs, data, expected):
    return dict(subject=replay.identity(inputs), batch=replay.identity(dict(cases=data, expected=expected)),
                trials=shared_views.TRIALS, controls=list(CONTROLS),
                effects=list(mutable_source_map.EFFECTS), singleton_cases=40)


def validate(observed):
    expected = evidence.canonical(measurement(sources(native.ROOT), *corpus()))
    require(all(evidence.canonical(observed.get(name)) == expected for name in PHASES),
            "incomplete mutable observations")


def exercise(compiler, root, work, run, env):
    work.mkdir()
    inputs = sources(root)
    data, expected = corpus()
    details = measurement(inputs, data, expected)
    path = work / "leases.bin"
    path.write_bytes(data)
    with phase(PHASES[0], **details):
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        for module in MODEL[:-1]:
            build(module)
        actual = execute(stage(MODEL[-1]), cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == data, "mutable model disagreement")
        require(all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"] for m in MODEL),
                "changed mutable model")
    unit = work / "views.rs"
    unit.write_bytes(inputs["views.rs"])
    with phase(PHASES[1], **details):
        lines = inputs["corpus.rs"].decode("ascii").split("\n")
        debug, optimized = a1.rust_outputs(run, work, lines, len(expected))
        require(debug == optimized == expected and path.read_bytes() == data, "mutable split disagreement")
    with phase(PHASES[2], **details):
        binary = work / "mutable-tests"
        run("rustc", "--edition=2024", "--target", native.HOST, "--test", unit, "-o", binary, cwd=work)
        run(binary, cwd=work)
        shared_views.compile_controls(work, env, CONTROLS)
        mutable_source_map.exercise(inputs, data, expected, work / 'effects', run)
    require(unit.read_bytes() == inputs["views.rs"] and (work / "__driver.rs").read_bytes() == inputs["corpus.rs"]
            and inputs == sources(native.ROOT), "changed mutable inputs")
    from tools import pair_program, span_copy
    selection = pair_program.exercise(inputs, details, work, stage, build, execute, run)
    span_copy.exercise(inputs, selection, work, stage, build, execute, run)
    from tools import mixed_loans
    mixed_loans.exercise(work / "mixed", run, env)
    print(f"Checked {shared_views.TRIALS} mutable histories, split tests and lifetime controls.", flush=True)
    from tools import mutable_lifetime
    mutable_lifetime.exercise(work / "caller", run)
