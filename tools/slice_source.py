"""Checked expressions for immutable byte-slice functions. The Rust mapping is trusted."""

from dataclasses import dataclass
from hashlib import sha256
import json
import re

from tools import native, r0, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

TOKEN = re.compile(rb"[ \t\n]+|\r\n|///[\x20-\x7e]*|[A-Za-z0-9_]+|::|->|\.\.|[()\[\],:;{}=+*!\.#&'<>?]")
MAX_BINDINGS = 16
MAX_TERM_BYTES = 16384


@dataclass(frozen=True)
class Signature:
    function: str
    record: str
    failure: str
    errors: tuple
    members: tuple


FIELD = Signature("parse", "Field", "Error", ("ShortHeader", "LengthOverflow", "ShortPayload"),
                  (("payload", "view"), ("consumed", "u16"), ("rest", "view")))


def lit(n):
    return {"lit": {"n": n}}


def binary(op, a, b):
    return {op: {"a": a, "b": b}}


@dataclass(frozen=True)
class Value:
    kind: str
    terms: tuple


class Extractor(r0.Parser):
    def __init__(self, data, signature):
        if len(data) > r0.MAX_SOURCE:
            raise r0.SourceError("source size limit", r0.MAX_SOURCE, kind="INCONCLUSIVE")
        self.signature = signature
        self.tokens = []
        self.index = 0
        self.locals = {}
        self.statements = 0
        self.guards = []
        self.operations = []
        pos = 0
        while pos < len(data):
            match = TOKEN.match(data, pos)
            if not match:
                raise r0.SourceError("outside slice token set", pos, kind="UNSUPPORTED")
            word = match[0].decode("ascii")
            if not word.isspace():
                self.tokens.append((word, pos, match.end()))
            pos = match.end()
        self.tokens.append(("", pos, pos))

    def words(self, pattern):
        for token in pattern.split():
            self.take(token)

    def fresh(self):
        if self.word in self.locals or self.word in ("u16", "usize"):
            self.fail("reserved or repeated binding", "UNSUPPORTED")
        return self.name()[0]

    def read(self, kind=None):
        value = self.locals.get(self.word)
        if value is None or (kind and value.kind != kind):
            self.fail("unknown or ill-typed binding")
        self.take()
        return value

    def natural(self):
        if not re.fullmatch("0|[1-9][0-9]{0,4}", self.word) or int(self.word) > 65535:
            self.fail("expected u16 constant", "UNSUPPORTED")
        return int(self.take()[0])

    def guard(self, left, right):
        self.words(f". ok_or ( {self.signature.failure} ::")
        if self.word not in self.signature.errors:
            self.fail("unknown error")
        tag = self.signature.errors.index(self.take()[0])
        self.words(") ?")
        self.guards.append(dict(left=left, right=right, failure=tag))

    def split(self):
        start, size = self.read("view").terms
        self.take(".")
        op = self.take()[0]
        self.operations.append(op)
        if op == "split_first_chunk":
            self.words(":: <")
            width = self.natural()
            self.words("> ( )")
            count = lit(width)
            prefix = Value("chunk", (start, width))
        elif op == "split_at_checked":
            self.words("( usize :: from (")
            count, = self.read("u16").terms
            self.words(") )")
            prefix = Value("view", (start, count))
        else:
            self.fail("unsupported slice method", "UNSUPPORTED")
        self.guard(count, size)
        return prefix, Value("view", (binary("add", start, count), binary("sub", size, count)))

    def indexed_byte(self):
        start, width = self.read("chunk").terms
        self.take("[")
        offset = self.natural()
        self.take("]")
        if offset >= width:
            self.fail("index outside fixed chunk", "UNSUPPORTED")
        self.operations.append("chunk_index")
        return {"byte": {"index": binary("add", start, lit(offset))}}

    def scalar(self):
        if self.word == "u16":
            self.words("u16 ::")
            op = self.take()[0]
            if op not in ("from_le_bytes", "from_be_bytes"):
                self.fail("unsupported decoder", "UNSUPPORTED")
            self.take("(")
            if self.word == "[":
                self.take("[")
                lo = self.indexed_byte()
                self.take(",")
                hi = self.indexed_byte()
                self.take("]")
            else:
                self.take("*")
                start, width = self.read("chunk").terms
                if width != 2:
                    self.fail("u16 decoding needs two bytes")
                lo, hi = ({"byte": {"index": i}} for i in (start, binary("add", start, lit(1))))
            self.take(")")
            if op == "from_be_bytes":
                lo, hi = hi, lo
            self.operations.append(op)
            return Value("u16", (binary("add", lo, binary("mul", hi, lit(256))),))
        value = self.read()
        if self.word == ";":
            self.operations.append("copy")
            return value
        if value.kind != "u16":
            self.fail("expected u16 operand")
        self.words(". checked_add (")
        increment = lit(self.natural())
        self.take(")")
        self.guard(value.terms[0], binary("sub", lit(65535), increment))
        self.operations.append("checked_add")
        return Value("u16", (binary("add", value.terms[0], increment),))

    def statement(self):
        if self.statements >= MAX_BINDINGS:
            self.fail("binding limit", "INCONCLUSIVE")
        self.statements += 1
        self.take("let")
        if self.word == "(":
            self.take("(")
            left = self.fresh()
            self.take(",")
            right = self.fresh()
            if left == right:
                self.fail("repeated pattern")
            self.words(") =")
            self.locals[left], self.locals[right] = self.split()
        else:
            name = self.fresh()
            self.take("=")
            self.locals[name] = self.scalar()
        self.take(";")
        if sum(len(canonical(v.terms)) for v in self.locals.values()) > MAX_TERM_BYTES:
            self.fail("expression budget", "INCONCLUSIVE")

    def declarations(self):
        sig = self.signature
        self.words("# ! [ forbid ( unsafe_code ) ]")
        derive = "# [ derive ( Debug , PartialEq , Eq ) ] pub"
        self.words(derive + " enum " + sig.failure + " {")
        for name in sig.errors:
            self.words(name + " ,")
        self.take("}")
        self.words(derive + " struct " + sig.record + " < ' a > {")
        for name, kind in sig.members:
            self.words("pub " + name + " :")
            self.words("& ' a [ u8 ] ," if kind == "view" else "u16 ,")
        self.take("}")
        while self.word.startswith("///"):
            self.take()
        self.words("pub fn " + sig.function + " (")
        parameter = self.fresh()
        self.words(f": & [ u8 ] ) -> Result < {sig.record} < ' _ > , {sig.failure} > {{")
        self.locals[parameter] = Value("view", (lit(0), "size"))

    def result(self):
        self.words("Ok ( " + self.signature.record + " {")
        expected = dict(self.signature.members)
        fields = {}
        while self.word != "}":
            name = self.take()[0]
            if name in fields or name not in expected:
                self.fail("unknown or repeated return member")
            local = name
            if self.word == ":":
                self.take(":")
                local = self.take()[0]
            if local not in self.locals or self.locals[local].kind != expected[name]:
                self.fail("unknown or ill-typed return value")
            fields[name] = self.locals[local]
            self.take(",")
        if fields.keys() != expected.keys():
            self.fail("missing return member")
        self.words("} ) }")
        return [term for name in expected for term in fields[name].terms]

    def extract(self):
        self.declarations()
        while self.word == "let":
            self.statement()
        outputs = self.result()
        if self.word:
            # Only this inactive module may follow. No strings, comments or
            # literals capable of hiding a delimiter in our lexical subset.
            self.words("# [ cfg ( test ) ] mod tests {")
            depth = 1
            while depth:
                token = self.take()[0]
                if token == "'" or token.startswith("///"):
                    self.fail("ambiguous test token", "UNSUPPORTED")
                depth += (token == "{") - (token == "}")
            if self.word:
                self.fail("trailing item", "UNSUPPORTED")
        return dict(guards=self.guards, outputs=outputs)


def variants(source):
    def edit(old, new):
        require(source.count(old) == 1, "review slice projection control sites")
        return source.replace(old, new)

    yield source, True
    yield edit(b"let consumed =", b"let copy = len;\n    let consumed =").replace(
        b"len.checked_add", b"copy.checked_add"), True
    yield edit(b"from_le_bytes(*header)", b"from_be_bytes([header[1], header[0]])"), True
    first = b"    let consumed = len.checked_add(2).ok_or(Error::LengthOverflow)?;\n"
    yield edit(first, b"").replace(b"    Ok(Field", first + b"    Ok(Field"), False
    yield edit(b"from_le_bytes", b"from_be_bytes"), False
    yield edit(b"checked_add(2)", b"checked_add(1)"), False
    yield edit(b"ok_or(Error::ShortHeader)", b"ok_or(Error::ShortPayload)"), False
    yield edit(b"(payload, rest)", b"(rest, payload)"), False
    yield edit(b"usize::from(len)", b"usize::from(consumed)"), False
    yield edit(b"        consumed,", b"        consumed: len,"), False
    yield edit(b"*header", b"[header[0], header[0]]"), False
    yield edit(b"let (payload,", b"let extra = consumed.checked_add(1).ok_or(Error::LengthOverflow)?;\n"
                                  b"    let (payload,"), False


def prepare(source, subject):
    variants_and_answers = list(variants(source))
    sources, answers = zip(*variants_and_answers)
    require(len(set(sources)) == len(sources), "duplicate slice projection case")
    trials = [Extractor(code, FIELD) for code in sources]
    programs = [trial.extract() for trial in trials]
    packet = canonical(programs)
    require(len(packet) <= native.MAX_PACKET, "oversized projection")
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/SliceKernel.lean", "lean/SliceProgram.lean", "tools/slice_source.py", "tools/r0.py")}
    result = canonical(answers)
    inputs.update(corpus=canonical([sha256(code).hexdigest() for code in sources]),
                  parser=canonical(subject), packet=packet, expected=result)
    details = dict(subject=subject, projection=replay.identity(inputs), operations=trials[0].operations,
                   matches=sum(answers), mismatches=len(answers)-sum(answers))
    return sources, packet, result, details


def exercise(source, subject, root, work, stage, build, execute, run, check, expected):
    sources, packet, result, details = prepare(source, subject)
    with phase("parser.correspondence", **details):
        unit = work / "projection.rs"
        for code, agrees in zip(sources, json.loads(result), strict=True):
            if agrees and code != source:
                check(code, expected)
            unit.write_bytes(code)
            run("rustc", *r0.compiler_flags(native.HOST), unit, cwd=work)
            require(unit.read_bytes() == code, "changed slice control")
        path = work / "slice.json"
        path.write_bytes(packet)
        build("SliceKernel")
        require((work / "SliceKernel.lean").read_bytes() == (native.ROOT / "lean/SliceKernel.lean").read_bytes(),
                "changed slice kernel")
        module = stage("SliceProgram")
        require((work / module).read_bytes() == (root / "lean" / module).read_bytes()
                == (native.ROOT / "lean" / module).read_bytes(), "changed projection consumer")
        actual = execute(module, cwd=work, limit=len(result))
        require(actual == result and path.read_bytes() == packet, "slice projection mismatch")
        require(prepare(source, subject)[3] == details, "changed slice inputs")


def validate(observed):
    from tools import length_field

    parser = observed.get("parser.model")
    inputs = length_field.input_files(native.ROOT)
    subject = replay.identity(inputs)
    require(type(parser) is dict and parser.get("subject") == subject, "missing or stale parser scope")
    expected = prepare(inputs[length_field.RUST[0]], subject)[3]
    require(canonical(observed.get("parser.correspondence")) == canonical(expected),
            "missing or stale slice correspondence")
