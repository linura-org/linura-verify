"""B1. Extract the effects of generic slot ownership transfers and normal destruction."""

from hashlib import sha256
import re

from tools import buffer_program, fixed_buffer, native, owned_buffer, replay
from tools.evidence import canonical
from tools.repository import require

PHASE = "ownership.correspondence"


class Parser(buffer_program.Parser):
    # Closure pipes and simple strings in the inactive test module only.
    token = re.compile(buffer_program.TOKEN.pattern + rb'|\||"[A-Za-z0-9_ ]*"')

    def local(self):
        name = self.name()[0]
        if name in {"drop", "std"}:
            self.fail("shadowed owner operation", "UNSUPPORTED")
        return name

    def extract(self):
        self.words("# ! [ forbid ( unsafe_code ) ] pub struct Buffer < T , const")
        if not re.fullmatch("[A-Z][A-Z_0-9]*", self.word) or self.word == "T":
            self.fail("invalid owner capacity")
        n = self.capacity = self.take()[0]
        self.words(f": usize > {{ slots : [ Option < T > ; {n} ] , len : usize , }}")
        header = f"impl < T , const {n} : usize >"
        self.words(f"{header} Buffer < T , {n} > {{ pub fn new ( ) -> Self {{ Self {{")
        self.words(f"slots : [ const {{ None }} ; {n} ] , len :")
        initial = self.number()
        self.words(", } } pub fn push ( & mut self ,")
        incoming = self.local()
        self.words(": T ) -> Result < ( ) , T > { if")
        guard = self.guard()
        self.words(f"{{ return Err ( {incoming} ) ; }} self . slots [")
        store = self.position()
        self.words(f"] = Some ( {incoming} ) ; self . len +=")
        advance = self.number()
        self.words("; Ok ( ( ) ) } pub fn pop ( & mut self ) -> Option < T > { let")
        last = self.local()
        self.words("= self . len . checked_sub (")
        decrement = self.number()
        self.words(") ? ; let")
        taken = self.local()
        if taken == last:
            self.fail("shadowed owner index")
        self.words("= self . slots [")
        take_last = self.word == last
        self.take(last if take_last else "0")
        self.words("] . take ( ) ; self . len =")
        shrink = self.word == last
        self.words(last if shrink else "self . len")
        self.words(f"; {taken} }} pub fn iter ( & self ) -> impl Iterator < Item = & T > {{ self . slots [ ..")
        stop = self.position()
        self.words("] . iter ( ) . map ( |")
        element = self.local()
        self.words(f"| {element} . as_ref ( ) . unwrap ( ) ) }} }}")
        self.words(f"{header} Drop for Buffer < T , {n} > {{ fn drop ( & mut self ) {{ while let Some (")
        owner = self.local()
        self.words(") = self . pop ( ) {")
        destroy = self.word == "drop"
        self.words("drop" if destroy else "std :: mem :: forget")
        self.words(f"( {owner} ) ; }} }} }}")
        if self.word:
            self.words("# [ cfg ( test ) ] mod tests {")
            depth = 1
            while depth:
                token = self.take()[0]
                depth += (token == "{") - (token == "}")
            if self.word:
                self.fail("trailing owner item", "UNSUPPORTED")
        return dict(initial=initial, guard=guard, store=store, advance=advance, decrement=decrement,
                    takeLast=take_last, shrink=shrink, stop=stop, destroy=destroy)


def trials(source):
    def edit(site, substitute):
        require(source.count(site) == 1, "review owner control sites")
        return source.replace(site, substitute)

    guard = b"self.len == N"
    yield source, True
    yield edit(guard, b"N <= self.len"), True
    yield edit(b"|x| x.", b"|slot| slot."), True
    yield edit(b"len: 0,", b"len: 1,"), False
    yield edit(guard, b"self.len != N"), False
    yield edit(b"slots[self.len]", b"slots[0]"), False
    yield edit(b"len += 1", b"len += 2"), False
    yield edit(b"checked_sub(1)", b"checked_sub(2)"), False
    yield edit(b"slots[last]", b"slots[0]"), False
    yield edit(b"self.len = last;", b"self.len = self.len;"), False
    yield edit(b"[..self.len]", b"[..N]"), False
    yield edit(b"drop(value);", b"std::mem::forget(value);"), False


def prepare(source, subject):
    codes, answers = zip(*trials(source))
    require(len(set(codes)) == len(codes), "duplicate owner program")
    packet = canonical([Parser(code).extract() for code in codes])
    require(len(packet) <= native.MAX_PACKET, "oversized owner program packet")
    expected = canonical(answers)
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/OwnerProgram.lean", "lean/OwnerKernel.lean", "tools/owner_program.py",
               "tools/buffer_program.py", "tools/r0.py")}
    inputs.update(owner=canonical(subject), packet=packet, result=expected,
                  codes=canonical([sha256(code).hexdigest() for code in codes]))
    return codes, packet, expected, dict(subject=subject, projection=replay.identity(inputs),
                                         accepted=sum(answers), refused=len(answers)-sum(answers))


def exercise(source, subject, work, stage, execute, run, check, answer):
    buffer_program.check_projection(source, subject, work, stage, execute, run, check, answer,
                                    PHASE, "owner-programs.json", "OwnerProgram", trials, prepare)


def validate(observed):
    fixture = owned_buffer.FIXTURE
    files = fixed_buffer.fixture_sources(fixture, ())
    inputs = fixed_buffer.fixture_inputs(fixture, native.ROOT)
    subject = fixed_buffer.subject(inputs, files)
    row = observed.get(fixture.phases()[0])
    require(type(row) is dict and row.get("subject") == subject, "stale owner subject")
    expected = prepare(files[fixture.rust[0]], subject)[3]
    require(canonical(observed.get(PHASE)) == canonical(expected), "missing or stale owner correspondence")
