"""A15. Reuse the B2 parser and test a second checked-read implementation."""

from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import buffer_program, fixed_buffer, native, r0, replay  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402

PROFILE = "profiles/buffer/fixed.rs"
FORMAT = "linura-verify.buffer-source-map/v1"
METHODS = ("new", "as_slice", "get", "push")
PHASE = "buffer.reads"
# The diagnostic describes the reviewed implementation only. The semantic
# campaign below also checks alternative programs, with independent answers.
REVIEWED = "9243470a0ade4a0bfa1f5943f163aad5652a306325dc9129534ec56c647a9639"


class Parser(buffer_program.Parser):
    read_guard = None

    def getter(self, parameter):
        if self.word != "if":
            return super().getter(parameter)
        self.words(f"if {parameter}")
        relation = self.take()[0]
        if relation not in ("<", "<="):
            self.fail("unsupported buffer read comparison", "UNSUPPORTED")
        self.read_guard = dict(bound=self.position(), inclusive=relation == "<=")
        self.words("{ Some ( self . bytes [")
        if self.word == parameter:
            self.take()
            index = None
        else:
            index = self.number()
        self.words("] ) } else { None }")
        return False, index


def project(source):
    require(type(source) is bytes and 0 < len(source) <= r0.MAX_SOURCE and source.isascii(),
            "invalid buffer source")
    parser = Parser(source)
    program = parser.extract()
    require(tuple(parser.spans) == METHODS, "wrong method inventory")
    methods = {name: dict(start=start, end=end, bytes=sha256(source[start:end]).hexdigest())
               for name, (start, end) in parser.spans.items()}
    return dict(program=program, guard=parser.read_guard), methods


def map_source(path, source):
    require(type(path) is str and path == PROFILE, "unexpected buffer source path")
    method, methods = project(source)
    require(method["guard"] is None and sha256(canonical(method["program"])).hexdigest() == REVIEWED,
            "changed reviewed buffer obligations")
    return dict(format=FORMAT, path=path, source=sha256(source).hexdigest(),
                methods=methods, obligations=("initialized-array", "private-length", "bounded-view",
                                              "checked-read", "unchanged-full-push"))


def repository_map(root):
    files = fixed_buffer.sources(Path(root).absolute() / "profiles/buffer")
    return map_source(PROFILE, files["fixed.rs"])


def trials(source):
    read = b"self.as_slice().get(index).copied()"
    direct = b"if index < self.len { Some(self.bytes[index]) } else { None }"
    require(source.count(read) == 1, "review read control site")
    yield source, True
    yield source.replace(read, direct), True
    yield source.replace(read, direct.replace(b"<", b"<=")), False
    yield source.replace(read, direct.replace(b"self.len", b"N")), False
    yield source.replace(read, direct.replace(b"[index]", b"[0]")), False
    yield source.replace(read, b"self.bytes.get(index).copied()"), False


def prepare(source, projection):
    codes, answers = zip(*trials(source))
    require(len(set(codes)) == 6, "duplicate checked-read source")
    methods, spans = zip(*(project(code) for code in codes))
    packet, expected = canonical(methods), canonical(answers)
    require(len(packet) <= native.MAX_PACKET, "oversized read packet")
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/BufferReads.lean", "tools/buffer_source_map.py")}
    inputs.update(base=canonical(projection), packet=packet, result=expected,
                  provenance=canonical(spans), diagnostic=canonical(map_source(PROFILE, source)),
                  codes=canonical([sha256(code).hexdigest() for code in codes]))
    return codes, packet, expected, dict(projection=projection, subject=replay.identity(inputs),
                                         accepted=sum(answers), refused=len(answers)-sum(answers))


def validate(observed, source, projection):
    require(canonical(observed.get(PHASE)) == canonical(prepare(source, projection)[3]),
            "missing or stale checked reads")


def controls(source):
    mutations = (
        source.replace(b"&self.bytes[..self.len]", b"&self.bytes[..N]", 1),
        source.replace(b"self.as_slice().get(index).copied()", b"self.bytes.get(index).copied()", 1),
        source.replace(b"return Err(value);", b"self.bytes[self.len] = value; return Err(value);", 1),
        source.replace(b"self.len += 1;", b"self.len += 2;", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective source mutation")
    return mutations


def report(root):
    result = repository_map(root)
    return {"format": result["format"], "path": result["path"], "source": result["source"],
            "methods": result["methods"], "obligations": result["obligations"],
            "diagnostic_only": True}


if __name__ == "__main__":
    root = Path(sys.argv[1]).absolute() if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]
    print(json.dumps(report(root), sort_keys=True))
