"""Model loop certificates and independently tested Rust fixtures."""

from hashlib import sha256

from tools import a1, a4, body_inventory, native, replay
from tools.evidence import canonical
from tools.benchmark import phase
from tools.repository import require

RUST = ("profiles/a7/lib.rs", "profiles/a7/corpus.rs")
MODEL = ("A7", "A7Cases", "A7Corpus")


def violation(pre, invariant, post, rank, transition):
    """Report one failed obligation. This diagnostic can never supply a proof."""
    for x in range(256):
        if not invariant(x):
            if pre(x):
                return "initiation", x
            continue
        try:
            y = transition(x)
        except ArithmeticError:
            return "fault", x
        if y is None:
            if not post(x):
                return "exit", x
            continue
        if type(y) is not int or not 0 <= y <= 255:
            return "fault", x
        if not invariant(y):
            return "preservation", x
        before, after = rank(x), rank(y)
        if type(before) is not int or type(after) is not int or not 0 <= after < before:
            return "descent", x
    return None


def source_shape(source):
    """Check the reviewed Rust loop shape before the compiled campaign runs."""
    bodies = body_inventory.scan("lib.rs", source)
    require(tuple(body.name for body in bodies) == ("drain", "fill"), "wrong A7 loop bodies")
    require(all(body.controls.count("while") == 1 for body in bodies), "A7 loop guard missing")
    fragments = {body.name: source[body.start:body.end].decode("ascii") for body in bodies}
    require("x = if" in fragments["drain"] and "x += 1" in fragments["fill"],
            "A7 loop update shape changed")
    require(all("return" not in body.exits and "break" not in body.exits for body in bodies),
            "A7 loop exit is not modeled")
    return dict(format="linura-verify.a7-loop-shape/v1",
                bodies=tuple(body.name for body in bodies),
                guards=tuple(body.name for body in bodies),
                updates=("drain:x=if", "fill:x+="))


def controls():
    def below(x):
        return x <= 240

    def always(_):
        return True

    def until(n):
        return lambda x: x + 1 if x < n else None

    def fill(pre=below, limit=240):
        return violation(pre, below, lambda x: x == 240, lambda x: 240 - x, until(limit))

    def drain(k):
        return violation(always, always, lambda x: x == 0, lambda x: x,
                         lambda x: max(0, x - k) if x else None)

    require(drain(7) is None and fill() is None, "A7 positive control")
    require(drain(0) == ("descent", 1) and fill(always) == ("initiation", 241)
            and fill(limit=241) == ("preservation", 240) and fill(limit=239) == ("exit", 239),
            "A7 missing negative control")


def fixture(root):
    files = a4.read_crate(root / "profiles/a7")
    require(files.keys() == {"lib.rs", "corpus.rs"}, "wrong loop fixture inventory")
    return {"profiles/a7/" + key: data for key, data in files.items()}


def exercise(work, stage, build, execute, run, parent):
    folder = work / "a7"
    folder.mkdir()
    inputs = fixture(native.ROOT)
    shape = source_shape(inputs[RUST[0]])
    inputs["tools/a7.py"] = (native.ROOT / "tools/a7.py").read_bytes()
    for name in MODEL:
        inputs[f"lean/{name}.lean"] = (work / stage(name)).read_bytes()
    subject = replay.identity(dict(inputs, loop_shape=canonical(shape), parent=parent.encode("ascii")))
    # These are mathematical endpoint specifications, independent of the update code.
    expected = bytes(0 if limit is None else max(i, limit)
                     for limit in (None, 240, None, 255) for i in range(256))
    scope = dict(subject=subject, cases=len(expected), expected=sha256(expected).hexdigest())
    with phase("a7.proofs", **scope):
        controls()
        for module in MODEL[:-1]:
            build(module)
        data = execute("A7Corpus.lean", cwd=work, limit=2 * len(expected))
        require(data[::2] == data[1::2] == expected, "A7 guard or lowering disagreement")
    with phase("a7.rust", **scope):
        unit = folder / "loops.rs"
        unit.write_bytes(inputs[RUST[0]])
        lines = inputs[RUST[1]].decode("ascii").splitlines()
        debug, optimized = a1.rust_outputs(run, folder, lines, len(expected))
        require(debug == optimized == expected, "A7 loop mismatch")
        require(fixture(native.ROOT) == {name: inputs[name] for name in RUST} and
                unit.read_bytes() == inputs[RUST[0]] and
                all((native.ROOT / key).read_bytes() == value for key, value in inputs.items()),
                "A7 inputs changed")
    return subject
