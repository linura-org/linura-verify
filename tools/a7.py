"""Model loop certificates and independently tested Rust fixtures."""

from hashlib import sha256
import re

from tools import a1, a4, body_inventory, buffer_program, native, replay, trust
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


class LoopParser(buffer_program.Parser):
    """The two signatures, effects and operand positions of the reviewed A7 profile."""
    token = re.compile(buffer_program.TOKEN.pattern + rb"|-")

    def project(self):
        sites = {}

        def operand(key, good, other):
            word, start, end = self.take()
            require(word in (good, other), "unsupported A7 loop operand")
            sites[key] = (start, end, other.encode("ascii"))
            return word == good

        self.words("""
            # ! [ forbid ( unsafe_code ) ]
            pub fn drain ( mut x : u8 , stride : u8 ) -> u8 {
              assert ! ( stride > 0 ) ; while x >
        """)
        above = operand("aboveZero", "0", "1")
        self.words("{ x = if x > stride { x -")
        stride = operand("useStride", "stride", "1")
        self.words("""
              } else { 0 } ; } x }
            pub fn fill ( mut x : u8 , limit : u8 ) -> u8 {
              while limit > x { x +=
        """)
        increment = operand("plusOne", "1", "2")
        self.words("; } x }")
        require(not self.word, "extra A7 loop item")
        return dict(aboveZero=above, useStride=stride, plusOne=increment), sites


def project(source):
    try:
        # Keep the bounded lexical inventory and consume every token, including
        # the order and multiplicity that an inventory of control kinds omits.
        bodies = body_inventory.scan("lib.rs", source)
        require(tuple(b.name for b in bodies) == ("drain", "fill"), "wrong bodies")
        return LoopParser(a4.uncomment(source)).project()
    except ValueError as exc:
        raise ValueError(f"A7 loop source outside the reviewed profile: {exc}") from exc


def source_shape(source):
    fields, _ = project(source)
    require(all(fields.values()), "A7 loop guard or update changed")
    return dict(format="linura-verify.a7-loop-shape/v1", bodies=("drain", "fill"), fields=fields)


def projections(source):
    shape = source_shape(source)
    _, sites = project(source)
    programs = {"original": source}
    rows = [shape["fields"]]
    for key, (start, end, replacement) in sites.items():
        code = source[:start] + replacement + source[end:]
        fields, _ = project(code)
        require([k for k, v in fields.items() if not v] == [key], "wrong A7 loop control")
        rows.append(fields)
        programs[key] = code
    return shape, programs, canonical(rows)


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


def prepare(parent):
    require(trust.identity(parent), "invalid A7 parent")
    inputs = fixture(native.ROOT)
    require(sha256(inputs[RUST[1]]).hexdigest() ==
            "f90d95fd1ce26c31028e2ffb86a11b34146e9732b366c2932e47823101205439",
            "changed A7 driver or parameter order")
    shape, programs, packet = projections(inputs[RUST[0]])
    for name in ("a7", "a1", "a4", "body_inventory", "buffer_program", "r0"):
        key = f"tools/{name}.py"
        inputs[key] = (native.ROOT / key).read_bytes()
    for module in MODEL:
        key = f"lean/{module}.lean"
        inputs[key] = (native.ROOT / key).read_bytes()
    subject = replay.identity(dict(inputs, loop_shape=canonical(shape), packet=packet,
                                   parent=parent.encode("ascii"), **programs))
    # Independent mathematical endpoints, including the two extra settings.
    expected = bytes(0 if limit is None else max(i, limit)
                     for limit in (None, 240, None, 255) for i in range(256))
    scope = dict(subject=subject, parent=parent, cases=len(expected), expected=sha256(expected).hexdigest(),
                 projection=sha256(packet).hexdigest(), controls=len(programs) - 1)
    return inputs, programs, packet, expected, scope


def validate(observed):
    row = observed.get("a7.proofs")
    require(type(row) is dict, "missing A7 loop proofs")
    expected = prepare(row.get("parent"))[-1]
    require(all(canonical(observed.get(key)) == canonical(expected) for key in ("a7.proofs", "a7.rust")),
            "stale A7 loop evidence")


def exercise(work, stage, build, execute, run, parent):
    inputs, programs, packet, expected, scope = prepare(parent)
    folder = work / "a7"
    folder.mkdir()
    with phase("a7.proofs", **scope):
        controls()
        for module in MODEL[:-1]:
            build(module)
        path = work / "a7-loops.json"
        path.write_bytes(packet)
        data = execute(stage("A7Corpus"), cwd=work, limit=2 * len(expected))
        require(data[::2] == data[1::2] == expected, "A7 guard or lowering disagreement")
        require(path.read_bytes() == packet and all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"]
                                                    for m in MODEL), "changed A7 loop inputs")
    with phase("a7.rust", **scope):
        unit = folder / "loops.rs"
        lines = inputs[RUST[1]].decode("ascii").split("\n")
        # A unit decrement still drains every byte to zero. This rejected
        # projection witnesses why endpoint agreement alone is insufficient.
        for key in ("useStride", "original"):
            unit.write_bytes(programs[key])
            debug, optimized = a1.rust_outputs(run, folder, lines, len(expected))
            require(debug == optimized == expected, "A7 loop mismatch")
            require(unit.read_bytes() == programs[key] and
                    (folder / "__driver.rs").read_bytes() == inputs[RUST[1]], "changed A7 driver inputs")
        require(prepare(parent)[-1] == scope and
                all((native.ROOT / key).read_bytes() == value for key, value in inputs.items()),
                "A7 inputs changed")
    return scope["subject"]
