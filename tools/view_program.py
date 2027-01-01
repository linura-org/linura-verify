"""A9 and A11. Project the immutable view API and check its owner-relative semantics."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, native, replay, sequence_program, shared_views, span_reborrow
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "borrow.correspondence"
PROOF = "ViewProgram"


class Parser(sequence_program.Parser):
    def fresh(self, *taken):
        name = self.name()[0]
        if name in (*taken, "acquire", "usize"):
            self.fail("ambiguous view binding", "UNSUPPORTED")
        return name

    def params(self, *taken):
        a = self.fresh(*taken)
        self.words(": usize ,")
        b = self.fresh(a, *taken)
        self.words(": usize ) -> Option < Loan < ' _ > > {")
        self.args = {a: "start", b: "count", "0": "zero"}

    def arg(self):
        if self.word not in self.args:
            self.fail("unresolved span argument")
        return self.args[self.take()[0]]

    def selected(self, name):
        actual = self.word == name
        self.take(name if actual else "0")
        return actual

    def boolean(self):
        if self.word not in ("true", "false"):
            self.fail("unknown view return")
        return self.take()[0] == "true"

    def extract(self):
        self.words("""
            # ! [ forbid ( unsafe_code ) ] pub struct Loan < ' a > ( & ' a [ u8 ] ) ;
            pub fn acquire (
        """)
        owner = self.fresh()
        self.words(": & [ u8 ] ,")
        self.params(owner)
        self.take("let")
        end = self.fresh(owner, *self.args)
        self.take("=")
        left = self.arg()
        self.words(". checked_add (")
        right = self.arg()
        self.words(f") ? ; {owner} . get (")
        start = self.arg()
        self.words(f".. {end} ) . map ( Loan ) }} impl Loan < ' _ > {{")
        while self.word.startswith("///"):
            self.take()
        self.words("pub fn subloan ( & self ,")
        self.params()
        self.words("acquire ( self . 0 ,")
        child_start = self.arg()
        self.take(",")
        child_count = self.arg()
        self.words(") } pub fn read ( & self ,")
        position = self.fresh()
        self.words(": usize ) -> Option < u8 > { self . 0 . get (")
        indexed = self.selected(position)
        self.words(") . copied ( ) } pub fn release (")
        consume = self.word == "self"
        if not consume:
            self.take("&")
        self.words("self ) { } } pub fn update (")
        target = self.fresh()
        self.words(": & mut [ u8 ] ,")
        index = self.fresh(target)
        self.words(": usize ,")
        value = self.fresh(target, index)
        self.words(": u8 ) -> bool { if let Some (")
        slot = self.fresh(target, index, value)
        self.words(f") = {target} . get_mut (")
        write_index = self.selected(index)
        self.words(f") {{ * {slot} =")
        write_value = self.selected(value)
        self.take(";")
        success = self.boolean()
        self.words("} else {")
        failure = self.boolean()
        self.words("} }")
        if self.word:
            self.fail("trailing view item", "UNSUPPORTED")
        return dict(lhs=left, rhs=right, beginAt=start, childStart=child_start, childCount=child_count,
                    indexedRead=indexed, consume=consume, indexedWrite=write_index, useValue=write_value,
                    onSuccess=success, onFailure=failure)


def trials(source):
    def edit(site, substitute):
        require(source.count(site) == 1, "review shared view control")
        return source.replace(site, substitute)

    add = b"start.checked_add(count)"
    yield source, True
    yield edit(add, b"count.checked_add(start)"), True
    yield source.replace(b"count", b"width"), True
    yield edit(add, b"start.checked_add(start)"), False
    yield edit(add, b"count.checked_add(count)"), False
    yield edit(b"start..end", b"0..end"), False
    yield edit(b"self.0, start, count", b"self.0, 0, count"), False
    yield edit(b"self.0, start, count", b"self.0, start, start"), False
    yield edit(b".get(index)", b".get(0)"), False
    yield edit(b"get_mut(index)", b"get_mut(0)"), False
    yield edit(b"*slot = value", b"*slot = 0"), False
    yield edit(b"true", b"false"), False
    yield edit(b"false", b"true"), False
    yield edit(b"release(self)", b"release(&self)"), False


def prepare(inputs, scoped, flat):
    codes, answers = zip(*trials(inputs["views.rs"]))
    require(len(set(codes)) == len(codes) == 14, "duplicate or missing shared view trial")
    packet = canonical([Parser(code).extract() for code in codes])
    require(len(packet) <= native.MAX_PACKET, "oversized view program packet")
    expected = canonical(answers)
    files = ("lean/ViewProgram.lean", "tools/view_program.py", "tools/view_cases.rs", "tools/r0.py",
             "tools/sequence_program.py")
    materials = {name: (native.ROOT / name).read_bytes() for name in files}
    materials.update(flat=canonical(flat), scoped=canonical(scoped), decisions=expected,
                     projections=packet, variants=canonical([sha256(c).hexdigest() for c in codes]),
                     reuse=shared_views.CONTROLS["E0382"].encode("ascii"))
    return codes, packet, expected, dict(projection=replay.identity(materials), flat=flat["subject"],
                                         scoped=scoped["subject"], accepted=sum(answers),
                                         refused=len(answers) - sum(answers))


def compare(run, env, work, codes):
    # Compile all alterations together, without changing either original driver.
    lines = ["#![forbid(unsafe_code)]", "#![allow(unused_variables, dead_code)]"]
    for i, code in enumerate(codes):
        (work / f"v{i}.rs").write_bytes(code)
        lines.append(f"mod v{i};")
    driver = (native.ROOT / "tools/view_cases.rs").read_text("ascii")
    debug, optimized = a1.rust_outputs(run, work, lines + driver.splitlines(), 1024)
    require(debug == optimized == b"14 view controls\n" and
            all((work / f"v{i}.rs").read_bytes() == code for i, code in enumerate(codes)),
            "changed view witnesses")
    # The same use after release refused by the real implementation must compile
    # when only the receiver changes to a borrow. Ordinary byte traces miss this.
    (work / "views.rs").write_bytes(codes[-1])
    shared_views.compile_cases(work, env, {"valid": shared_views.CONTROLS["E0382"]}, shared_views.rejection)
    require((work / "views.rs").read_bytes() == codes[-1], "changed nonconsuming receiver")


def exercise(inputs, scoped, work, stage, execute, run, env):
    flat = shared_views.measurement(native.ROOT)
    codes, packet, expected, details = prepare(inputs, scoped, flat)
    with phase(PHASE, **details):
        path = work / "view-programs.json"
        path.write_bytes(packet)
        module = stage(PROOF)
        result = execute(module, cwd=work, limit=len(expected))
        require(result == expected and path.read_bytes() == packet, "view projection disagreement")
        require((work / module).read_bytes() == (native.ROOT / "lean" / module).read_bytes(),
                "changed view proof")
        with TemporaryDirectory(dir=work) as directory:
            compare(run, env, Path(directory), codes)
        require(prepare(inputs, scoped, shared_views.measurement(native.ROOT))[3] == details,
                "changed shared view inputs")


def validate(observed):
    inputs = span_reborrow.sources(native.ROOT)
    scoped = span_reborrow.measurement(inputs, *span_reborrow.corpus())
    flat = shared_views.measurement(native.ROOT)
    expected = prepare(inputs, scoped, flat)[3]
    for name in ("borrow.model", "borrow.rust", "borrow.controls"):
        require(canonical(observed.get(name)) == canonical(flat), "unbound flat loan observations")
    for name in span_reborrow.PHASES:
        require(canonical(observed.get(name)) == canonical(scoped), "unbound nested loan observations")
    require(canonical(observed.get(PHASE)) == canonical(expected), "stale loan correspondence")
