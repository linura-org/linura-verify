"""Project nested parser calls and their error and continuation behavior."""

from hashlib import sha256
import re

from tools import field_sequence, native, r0, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

TOKEN = re.compile(rb"[ \t\n]+|\r\n|///[\x20-\x7e]*|[A-Za-z0-9_]+|::|->|\.\.|!=|==|\+=|[()\[\],:;{}=+*!\.#&'<>?|\-]")
WRAPPER = b"#![forbid(unsafe_code)]\npub mod field;\npub mod sequence;\n"


class Parser(r0.Parser):
    def __init__(self, source):
        if len(source) > r0.MAX_SOURCE:
            raise r0.SourceError("sequence source limit", r0.MAX_SOURCE, kind="INCONCLUSIVE")
        self.tokens = []
        self.index = pos = 0
        while pos < len(source):
            match = TOKEN.match(source, pos)
            if not match:
                raise r0.SourceError("outside sequence token set", pos, kind="UNSUPPORTED")
            token = match[0].decode("ascii")
            if not token.isspace():
                self.tokens.append((token, pos, match.end()))
            pos = match.end()
        self.tokens.append(("", pos, pos))

    def words(self, pattern):
        for token in pattern.split():
            self.take(token)

    def number(self):
        if not re.fullmatch("0|[1-9][0-9]{0,2}", self.word) or int(self.word) > 255:
            self.fail("unsupported sequence literal", "UNSUPPORTED")
        return int(self.take()[0])

    def offset(self):
        if self.word == self.base:
            self.take()
            return None
        return self.number()

    def payload(self):
        self.words("field .")
        if self.word not in ("payload", "rest"):
            self.fail("unresolved field view")
        return self.take()[0] == "payload"

    def signature(self):
        self.words("""
            # ! [ forbid ( unsafe_code ) ]
            use crate :: field :: { self , Error } ;
            # [ derive ( Debug ) ] pub struct View < ' a > {
                pub offset : usize , pub depth : u8 , pub payload : & ' a [ u8 ] , }
            # [ derive ( Debug , PartialEq , Eq ) ] pub struct Failure {
                pub offset : usize , pub depth : u8 , pub reason : Error , }
            pub struct Report < ' a > {
                pub fields : Vec < View < ' a > > , pub end : Result < usize , Failure > , }
            fn scan < ' a > ( mut
        """)
        self.data = self.name()[0]
        self.words(": & ' a [ u8 ] , mut")
        self.base = self.name()[0]
        bound = {self.data, self.base, "field", "fields", "depth", "reason", "scan", "usize"}
        if len(bound) != 8:
            self.fail("ambiguous scanner parameters", "UNSUPPORTED")
        self.words(""": usize , depth : u8 , fields : & mut Vec < View < ' a > > ,
            ) -> Result < usize , Failure > {""")

    def scanner(self):
        self.words(f"while ! {self.data} . is_empty ( ) {{")
        self.words(f"let field = field :: parse ( {self.data} ) . map_err ( | reason | Failure {{ offset :")
        failure = self.offset()
        self.words(", depth , reason , } ) ? ; fields . push ( View { offset :")
        emitted = self.offset()
        self.words(", depth , payload :")
        payload = self.payload()
        self.words(", } ) ; if depth")
        guard = {">": "positive", "!=": "nonzero", "==": "zero"}.get(self.word)
        if guard is None:
            self.fail("unsupported depth test", "UNSUPPORTED")
        self.take()
        self.words("0 {")
        propagate = self.word != "let"
        if not propagate:
            self.words("let _ =")
        self.words("scan (")
        child = self.payload()
        self.words(f", {self.base} +")
        increment = self.number()
        self.words(", depth -")
        decrement = self.number()
        self.words(", fields )")
        if propagate:
            self.take("?")
        self.words("; }")
        self.take(self.base)
        if self.word == "+=":
            self.take()
        else:
            self.words(f"= {self.base} +")
        consumed = self.word == "usize"
        self.words("usize :: from ( field . consumed )" if consumed else "field . payload . len ( )")
        self.words(f"; {self.data} =")
        rest = not self.payload()
        self.words("; } Ok (")
        exit_at = self.offset()
        self.words(") }")
        return dict(faultAt=failure, emitAt=emitted, emitPayload=payload, guard=guard,
                    childPayload=child,
                    childOffset=increment, decrement=decrement, propagate=propagate,
                    advanceConsumed=consumed, takeRest=rest, exitAt=exit_at)

    def extract(self):
        self.signature()
        result = self.scanner()
        while self.word.startswith("///"):
            self.take()
        self.words("pub fn parse ( input : & [ u8 ] , depth : u8 ) -> Report < ' _ > {")
        self.words("let mut fields = Vec :: new ( ) ; let end = scan ( input ,")
        result["initial"] = self.number()
        self.words(", depth , & mut fields ) ; Report { fields , end } }")
        if self.word:
            self.words("# [ cfg ( test ) ] mod tests {")
            depth = 1
            while depth:
                token = self.take()[0]
                if token == "'" or token.startswith("///"):
                    self.fail("ambiguous test token", "UNSUPPORTED")
                depth += (token == "{") - (token == "}")
            if self.word:
                self.fail("trailing item", "UNSUPPORTED")
        return result


def trials(source):
    def edit(site, substitute):
        require(source.count(site) == 1, "review sequence program mutation sites")
        return source.replace(site, substitute)

    yield source, True
    yield edit(b"depth > 0", b"depth != 0"), True
    yield edit(b"base +=", b"base = base +"), True
    for code in field_sequence.controls(source):
        yield code, False
    yield edit(b"scan(input, 0,", b"scan(input, 1,"), False
    yield edit(b"View {\n            offset: base,", b"View {\n            offset: 0,"), False
    yield edit(b"payload: field.payload,", b"payload: field.rest,"), False
    yield edit(b"scan(field.payload,", b"scan(field.rest,"), False
    yield edit(b"base + 2,", b"base + 1,"), False
    yield edit(b"depth > 0", b"depth == 0"), False
    yield edit(b"depth - 1,", b"depth - 0,"), False
    yield edit(b"usize::from(field.consumed)", b"field.payload.len()"), False
    yield edit(b"data = field.rest;", b"data = field.payload;"), False
    yield edit(b"Ok(base)", b"Ok(0)"), False


def prepare(source, subject):
    codes, answers = zip(*trials(source))
    require(len(set(codes)) == len(codes), "duplicate sequence control")
    programs = [Parser(code).extract() for code in codes]
    original = programs[0]
    changed = []
    require(original["guard"] == "positive" and programs[1] == original | {"guard": "nonzero"}
            and programs[2] == original, "unexpected sequence equivalence")
    for program in programs[3:]:
        delta = [key for key, value in original.items() if program[key] != value]
        require(len(delta) == 1, "unexpected sequence effect changes")
        changed.extend(delta)
    require(sorted(changed) == sorted(original), "missing or repeated effect control")
    packet = canonical(programs)
    require(len(packet) <= native.MAX_PACKET, "oversized sequence programs")
    expected = canonical(answers)
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/SequenceKernel.lean", "lean/SequenceProgram.lean", "tools/sequence_program.py", "tools/r0.py")}
    inputs.update(sequence=canonical(subject), packet=packet, result=expected,
                  codes=canonical([sha256(code).hexdigest() for code in codes]), wrapper=WRAPPER)
    return codes, packet, expected, dict(subject=subject, projection=replay.identity(inputs),
                                         accepted=sum(answers), refused=len(answers)-sum(answers))


def exercise(files, subject, work, stage, build, execute, run, check, answer):
    source = files["sequence.rs"]
    codes, packet, expected, details = prepare(source, subject)
    with phase("sequence.correspondence", **details):
        wrapper = work / "projection.rs"
        wrapper.write_bytes(WRAPPER)
        unit = work / "sequence.rs"
        for code in codes:
            unit.write_bytes(code)
            run("rustc", *r0.compiler_flags(native.HOST), wrapper, cwd=work)
            require(unit.read_bytes() == code and wrapper.read_bytes() == WRAPPER
                    and (work / "field.rs").read_bytes() == files["field.rs"], "changed sequence control")
        for code, accepted in trials(source):
            if accepted and code != source:
                check(code, answer)
        path = work / "sequence-programs.json"
        path.write_bytes(packet)
        build("SequenceKernel")
        require((work / "SequenceKernel.lean").read_bytes() == (native.ROOT / "lean/SequenceKernel.lean").read_bytes(),
                "changed sequence kernel")
        module = stage("SequenceProgram")
        require((work / module).read_bytes() == (native.ROOT / "lean" / module).read_bytes(),
                "changed sequence proof")
        result = execute(module, cwd=work, limit=len(expected))
        require(result == expected and path.read_bytes() == packet, "sequence correspondence disagreement")
        require(prepare(source, subject)[3] == details, "changed sequence inputs")


def validate(observed):
    files, _, subject = field_sequence.subject_inputs(native.ROOT)
    row = observed.get("sequence.model")
    require(type(row) is dict and row.get("subject") == subject, "stale sequence subject")
    expected = prepare(files["sequence.rs"], subject)[3]
    require(canonical(observed.get("sequence.correspondence")) == canonical(expected),
            "missing or stale sequence correspondence")
