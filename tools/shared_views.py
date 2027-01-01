"""One-owner loan histories and a separate Rust lifetime comparison."""

from hashlib import sha256
from itertools import product
import json
import subprocess

from tools import a1, a4, native, replay, shared_view_source_map, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require, unique_object

MODEL = ("SliceBounds", "SharedViews", "SharedViewsTests")
RUST = ("views.rs", "corpus.rs")
TRIALS = 24400


def cases():
    for size in range(5):
        for fields in product(range(size + 2), repeat=5):
            for order in (0, 1):
                yield size, *fields, order


def oracle(size, a, b, c, d, i, order):
    owner = bytearray(3 + 19 * j for j in range(size))

    def probe(start, count):
        if start + count > size:
            return bytes((0, 0))
        if i >= count:
            return bytes((1, 0))
        return bytes((2, owner[start + i]))

    left, right = probe(a, b), probe(c, d)
    survivor = left if order else right
    if i < size:
        owner[i] = 249
    return left + right + survivor + bytes([i < size]) + owner + probe(a, b)


def corpus():
    inputs, expected = bytearray(), bytearray()
    for case in cases():
        inputs.extend(case)
        expected.extend(oracle(*case))
    require(len(inputs) == TRIALS * 7 and max(len(inputs), len(expected)) <= native.MAX_PACKET,
            "wrong loan corpus")
    return bytes(inputs), bytes(expected)


# Keep the surviving loan in use after the operation under test. Rust can
# end a borrow earlier when the wrapper is never used again.
START = """mod views;
pub fn check() {
    let mut owner = vec![42u8, 99];
    let left = views::acquire(&owner, 0, 2).unwrap();
    let right = views::acquire(&owner, 1, 1).unwrap();
    left.release();
"""
CONTROLS = {
    "valid": START + """    right.release();
    views::update(&mut owner, 0, 7);
    drop(owner);
}""",
    "E0502": START + """    views::update(&mut owner, 0, 7);
    right.release();
}""",
    "E0505": START + """    drop(owner);
    right.release();
}""",
    "E0382": START + """    right.release();
    let _ = right.read(0);
}""",
    "E0515": """mod views;
pub fn escape<'a>() -> views::Loan<'a> {
    let owner = [1u8];
    views::acquire(&owner, 0, 1).unwrap()
}""",
}


def rejection(status, raw, expected):
    require(status == 1 and expected in CONTROLS and expected != "valid", "unexpected rustc failure")
    line = {"E0502": 7, "E0505": 7, "E0382": 8, "E0515": 4}[expected]
    check_diagnostic(raw, expected, line)


def check_diagnostic(raw, expected, site):
    records = [json.loads(line, object_pairs_hook=unique_object) for line in raw.splitlines()]
    require(all(type(row) is dict and row.get("$message_type") == "diagnostic" for row in records),
            "unexpected rustc output")
    errors = [r for r in records if r.get("level") == "error"]
    require(len(errors) == 2 and errors[1].get("code") is None and not errors[1].get("spans")
            and errors[1].get("message", "").startswith("aborting due to 1 previous error"),
            "unexpected rustc error inventory")
    primary = [span for span in errors[0]["spans"] if span["is_primary"] is True]
    require(errors[0].get("code") and errors[0]["code"]["code"] == expected
            and len(primary) == 1 and primary[0]["file_name"] == "control.rs"
            and primary[0]["line_start"] == site, "wrong loan control diagnostic")


def check_controls(work, env):
    compile_controls(work, env, CONTROLS)


def compile_controls(work, env, controls):
    require(list(controls) == list(CONTROLS), "incomplete lifetime controls")
    compile_cases(work, env, controls, rejection)


def compile_cases(work, env, controls, reject):
    path = work / "control.rs"
    for label, code in controls.items():
        path.write_text(code, encoding="ascii")
        output = work / (label + ".rmeta")
        args = ["rustc", "--edition=2024", "--target", native.HOST, "--error-format=json",
                "--crate-type=lib", "--emit=metadata", "control.rs", "-o", output]
        try:
            native.run_tool(args, env=env, cwd=work, limit=65536, capture_errors=True)
        except subprocess.CalledProcessError as exc:
            reject(exc.returncode, exc.output, label)
            require(not output.exists(), "rejected borrow left metadata")
        else:
            require(label == "valid" and output.is_file() and output.stat().st_size, "invalid borrow compiled")
        require(path.read_text(encoding="ascii") == code, "changed borrow control")


def validate(observed):
    phases = ("borrow.model", "borrow.rust", "borrow.controls")
    require(set(phases) <= observed.keys(), "missing loan measurement")
    scope = observed[phases[0]]
    require(type(scope) is dict and set(scope) == {"subject", "corpus", "expected", "trials", "controls"}
            and type(scope["trials"]) is int and scope["trials"] == TRIALS and scope["controls"] == list(CONTROLS)
            and all(trust.identity(scope[k]) for k in ("subject", "corpus", "expected"))
            and all(comparable(observed[name]) == comparable(scope) for name in phases[1:]),
            "inconsistent loan measurements")


def campaign(root):
    folder = native.ROOT / "profiles/borrow"
    files = a4.read_crate(folder)
    require(set(files) == set(RUST), "unexpected loan sources")
    source_map = shared_view_source_map.map_source("profiles/borrow/views.rs", files["views.rs"])
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    for path in ("tools/a1.py", "tools/a4.py", "tools/native.py", "tools/shared_views.py",
                 "tools/shared_view_source_map.py", "tools/view_program.py", "tools/r0.py",
                 "tools/sequence_program.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    context = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    data, expected = corpus()
    subject = replay.identity(dict(inputs, **files, context=context, source_map=canonical(source_map)))
    scope = dict(subject=subject, corpus=sha256(data).hexdigest(),
                 expected=sha256(expected).hexdigest(), trials=TRIALS, controls=list(CONTROLS))
    return files, inputs, data, expected, scope


def measurement(root):
    return campaign(root)[-1]


def exercise(compiler, root, work, run, env):
    folder = native.ROOT / "profiles/borrow"
    files, inputs, data, expected, scope = campaign(root)
    work.mkdir()
    path = work / "views.bin"
    path.write_bytes(data)
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    with phase("borrow.model", **scope):
        for module in MODEL[:-1]:
            build(module)
        result = execute(stage(MODEL[-1]), cwd=work, limit=len(expected))
        require(result == expected and path.read_bytes() == data, "loan model differs from oracle")

    unit = work / "views.rs"
    unit.write_bytes(files["views.rs"])
    with phase("borrow.rust", **scope):
        driver = files["corpus.rs"].decode("ascii").splitlines()
        debug, optimized = a1.rust_outputs(run, work, driver, len(expected))
        require(debug == optimized == expected and path.read_bytes() == data, "shared view mismatch")
    with phase("borrow.controls", **scope):
        check_controls(work, env)
    require((work / "__driver.rs").read_bytes() == "\n".join(driver).encode("ascii"), "changed loan driver")
    require(unit.read_bytes() == files["views.rs"] and a4.read_crate(folder) == files and
            all((native.ROOT / name).read_bytes() == value for name, value in inputs.items()), "loan inputs changed")
    print("Shared views " + json.dumps(scope, sort_keys=True), flush=True)
