"""Checked expressions and ordered effects of a const-capacity initialized byte buffer."""

from hashlib import sha256
import re

from tools import fixed_buffer, native, r0, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

# Closed token set. No strings, comments or character literals can hide a delimiter.
TOKEN = re.compile(rb"[ \t\n]+|\r\n|[A-Za-z0-9_]+|::|->|\.\.|==|!=|>=|<=|\+=|[()\[\],:;{}=+*!\.#&<>?]")
MAX_COMMANDS = 12


class Parser(r0.Parser):
    token = TOKEN

    def __init__(self, source):
        if len(source) > r0.MAX_SOURCE:
            raise r0.SourceError("buffer source limit", r0.MAX_SOURCE, kind="INCONCLUSIVE")
        self.tokens = []
        self.index = pos = 0
        while pos < len(source):
            match = self.token.match(source, pos)
            if not match:
                raise r0.SourceError("outside buffer syntax", pos, kind="UNSUPPORTED")
            word = match[0].decode("ascii")
            if not word.isspace():
                self.tokens.append((word, pos, match.end()))
            pos = match.end()
        self.tokens.append(("", pos, pos))

    def words(self, pattern):
        for word in pattern.split():
            self.take(word)

    def number(self):
        if not re.fullmatch("0|[1-9][0-9]{0,2}", self.word) or int(self.word) > 255:
            self.fail("unsupported buffer constant", "UNSUPPORTED")
        return int(self.take()[0])

    def position(self):
        if self.word == "self":
            self.words("self . len")
            return "length"
        if self.word == self.capacity:
            self.take()
            return "capacity"
        return {"literal": {"n": self.number()}}

    def datum(self):
        if self.word == self.incoming:
            self.take()
            return "incoming"
        return {"byte": {"n": self.number()}}

    def guard(self):
        left = self.position()
        op = self.take()[0]
        right = self.position()
        if (left, right) == ("capacity", "length"):
            op = {"<=": ">=", ">": "<", "==": "==", "!=": "!="}.get(op)
        elif (left, right) != ("length", "capacity"):
            self.fail("expected length and capacity")
        relation = {"==": "full", ">=": "atLeast", "!=": "different", "<": "below"}.get(op)
        if relation is None:
            self.fail("unsupported capacity guard", "UNSUPPORTED")
        return relation

    def command(self):
        self.words("self .")
        if self.word == "bytes":
            self.words("bytes [")
            index = self.position()
            self.words("] =")
            value = self.datum()
            self.take(";")
            return {"store": dict(atPos=index, value=value)}
        self.take("len")
        if self.word == "+=":
            self.take()
        else:
            self.words("= self . len +")
        increment = self.number()
        self.take(";")
        return {"advance": dict(delta=increment)}

    def structure(self):
        self.words("# ! [ forbid ( unsafe_code ) ] pub struct Buffer < const")
        if not re.fullmatch("[A-Z][A-Z_0-9]*", self.word):
            self.fail("expected const parameter")
        self.capacity = self.take()[0]
        self.words(f": usize > {{ bytes : [ u8 ; {self.capacity} ] , len : usize , }}")
        self.words(f"impl < const {self.capacity} : usize > Buffer < {self.capacity} > {{")

    def span(self, name, start):
        self.spans[name] = self.tokens[start][1], self.tokens[self.index - 1][2]

    def views(self):
        start = self.index
        self.words("pub fn as_slice ( & self ) -> & [ u8 ] { & self . bytes [ ..")
        stop = self.position()
        self.words("] }")
        self.span("as_slice", start)
        start = self.index
        self.words("pub fn get ( & self ,")
        parameter = self.name()[0]
        self.words(": usize ) -> Option < u8 > {")
        through, fixed_index = self.getter(parameter)
        self.take("}")
        self.span("get", start)
        return dict(stop=stop, throughView=through, fixedIndex=fixed_index)

    def getter(self, parameter):
        self.words("self .")
        through = self.word == "as_slice"
        self.words("as_slice ( )" if through else "bytes")
        self.words(". get (")
        if self.word == parameter:
            self.take()
            fixed_index = None
        else:
            fixed_index = self.number()
        self.words(") . copied ( )")
        return through, fixed_index

    def extract(self):
        self.spans = {}
        self.structure()
        start = self.index
        self.words("pub const fn new ( ) -> Self { Self { bytes : [")
        fill = self.number()
        self.words(f"; {self.capacity} ] , len :")
        initial = self.number()
        self.words(", } }")
        self.span("new", start)
        views = self.views()
        start = self.index
        self.words("pub fn push ( & mut self ,")
        self.incoming = self.name()[0]
        self.words(": u8 ) -> Result < ( ) , u8 > { if")
        guard = self.guard()
        self.words("{ return Err (")
        error = self.datum()
        self.words(") ; }")
        steps = []
        while self.word == "self":
            if len(steps) == MAX_COMMANDS:
                self.fail("command limit", "INCONCLUSIVE")
            steps.append(self.command())
        self.words("Ok ( ( ) ) }")
        self.span("push", start)
        self.take("}")
        if self.word:
            self.words("# [ cfg ( test ) ] mod tests {")
            depth = 1
            while depth:
                word = self.take()[0]
                depth += (word == "{") - (word == "}")
            if self.word:
                self.fail("trailing item", "UNSUPPORTED")
        return dict(fill=fill, initial=initial, **views, rejectWhen=guard, onError=error, steps=steps)


def trials(source):
    def edit(site, substitute):
        require(source.count(site) == 1, "review buffer program control sites")
        return source.replace(site, substitute)

    guard = b"self.len == N"
    store = b"self.bytes[self.len] = value;"
    increment = b"self.len += 1;"
    yield source, True
    yield edit(guard, b"N <= self.len"), True
    yield edit(increment, b"self.len = self.len + 1;"), True
    yield edit(b"[0; N]", b"[1; N]"), False
    yield edit(b"len: 0,", b"len: 1,"), False
    yield edit(b"[..self.len]", b"[..N]"), False
    yield edit(b"self.as_slice().get(index)", b"self.bytes.get(index)"), False
    yield edit(b".get(index)", b".get(0)"), False
    yield edit(guard, b"self.len != N"), False
    yield edit(b"return Err(value)", b"return Err(0)"), False
    yield edit(store, b"self.bytes[0] = value;"), False
    yield edit(store, b"self.bytes[self.len] = 0;"), False
    yield edit(increment, b"self.len += 2;"), False
    yield edit(store + b"\n        " + increment, increment + b"\n        " + store), False
    yield edit(increment, b""), False


def prepare(source, subject):
    codes, answers = zip(*trials(source))
    require(len(set(codes)) == len(codes), "duplicate buffer program case")
    packet = canonical([Parser(code).extract() for code in codes])
    require(len(packet) <= native.MAX_PACKET, "oversized buffer program packet")
    expected = canonical(answers)
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/BufferKernel.lean", "lean/BufferProgram.lean", "tools/buffer_program.py", "tools/r0.py")}
    inputs.update(buffer=canonical(subject), packet=packet, result=expected,
                  codes=canonical([sha256(code).hexdigest() for code in codes]))
    return codes, packet, expected, dict(subject=subject, projection=replay.identity(inputs),
                                         accepted=sum(answers), refused=len(answers)-sum(answers))


def exercise(source, subject, work, stage, build, execute, run, check, answer):
    def stage_buffer(name):
        build("BufferKernel")
        require((work / "BufferKernel.lean").read_bytes() == (native.ROOT / "lean/BufferKernel.lean").read_bytes(),
                "changed buffer kernel")
        return stage(name)

    from tools import buffer_source_map

    scope = check_projection(source, subject, work, stage_buffer, execute, run, check, answer,
                     "buffer.correspondence", "buffer-programs.json", "BufferProgram", trials, prepare)
    check_projection(source, scope["projection"], work, stage, execute, run, check, answer,
                     buffer_source_map.PHASE, "buffer-reads.json", "BufferReads",
                     buffer_source_map.trials, buffer_source_map.prepare)
    print("Fixed buffer checked guarded reads and source spans.", flush=True)


def check_projection(source, subject, work, stage, execute, run, check, answer,
                     measurement, filename, proof, variants, assemble):
    codes, packet, expected, details = assemble(source, subject)
    with phase(measurement, **details):
        unit = work / "projection.rs"
        for code in codes:
            unit.write_bytes(code)
            run("rustc", *r0.compiler_flags(native.HOST), unit, cwd=work)
            require(unit.read_bytes() == code, "changed buffer control")
        for code, accepted in variants(source):
            if accepted and code != source:
                check(code, answer)
        path = work / filename
        path.write_bytes(packet)
        module = stage(proof)
        require((work / module).read_bytes() == (native.ROOT / "lean" / module).read_bytes(),
                "changed buffer proof")
        result = execute(module, cwd=work, limit=len(expected))
        require(result == expected and path.read_bytes() == packet, "buffer correspondence disagreement")
        require(assemble(source, subject)[3] == details, "changed buffer inputs")
    return details


def validate(observed):
    fixture = fixed_buffer.FIXTURE
    files = fixed_buffer.fixture_sources(fixture, ())
    inputs = fixed_buffer.fixture_inputs(fixture, native.ROOT)
    subject = fixed_buffer.subject(inputs, files)
    row = observed.get("buffer.model")
    require(type(row) is dict and row.get("subject") == subject, "stale buffer subject")
    expected = prepare(files[fixture.rust[0]], subject)[3]
    require(canonical(observed.get("buffer.correspondence")) == canonical(expected),
            "missing or stale buffer correspondence")
    from tools import buffer_source_map
    buffer_source_map.validate(observed, files[fixture.rust[0]], expected["projection"])
