"""Checked Result patterns for the terminal observation of a nested field scan."""

from hashlib import sha256
from itertools import product

from tools import a1, field_sequence, native, r0, replay, sequence_program
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.patterns"
# This adapter projects terminal. Keep the complete caller pin even with the
# independent wire check. Review the surrounding caller before changing
# its imports, dispatch, integer conversions or transcript format.
MAIN = "330888f45395d1e583d8487a15b97061d0c3a32fbd9a073014cac13ec9736741"
REASONS = ("ShortHeader", "LengthOverflow", "ShortPayload")


class Patterns(sequence_program.Parser):
    """Recognize disjoint Result arms and bind the two record fields by name."""

    def bind(self, seen):
        # An explicitly unused binding in a control remains an identifier.
        # A bare wildcard has different coverage semantics and is unsupported.
        if self.word.startswith("_") and r0.NAME.fullmatch(self.word[1:]):
            name = self.take()[0]
        else:
            name = self.name()[0]
        if name in seen:
            self.fail("ambiguous pattern binding", "UNSUPPORTED")
        seen.add(name)
        return name

    def failure(self, seen):
        self.words("sequence :: Failure {")
        fields = {}
        while self.word != "}":
            field = self.word
            if field not in ("reason", "offset", "depth") or field in fields:
                self.fail("unknown or repeated failure field")
            if field == "reason":
                self.words("reason : field :: Error ::")
                if self.word not in REASONS:
                    self.fail("unsupported error pattern", "UNSUPPORTED")
                fields[field] = 1 + REASONS.index(self.take()[0])
            else:
                if self.tokens[self.index + 1][0] == ":":
                    self.words(field + " :")
                fields[field] = self.bind(seen)
            if self.word != "}":
                self.take(",")
        if len(fields) != 3:
            self.fail("incomplete failure pattern")
        self.take("}")
        return fields["reason"], fields["depth"], fields["offset"]

    def expression(self, binding):
        if binding is not None and self.word == binding:
            self.take()
            return None
        return self.number()

    def arm(self, param):
        start = self.tokens[self.index][1]
        seen = {param, "terminal", "field", "sequence", "usize"}
        if self.word == "Ok":
            self.words("Ok (")
            kind, level, cursor = 0, None, self.bind(seen)
        elif self.word == "Err":
            self.words("Err (")
            kind, level, cursor = self.failure(seen)
        else:
            self.fail("unsupported result pattern", "UNSUPPORTED")
        self.take(")")
        end = self.take("=")[2]
        if self.take(">")[1] != end:
            self.fail("split match arrow")
        output = self.take("(")[1]
        tag = self.number()
        self.take(",")
        depth = self.expression(level)
        self.take(",")
        offset = self.expression(cursor)
        self.words(") ,")
        self.sites.append(dict(kind=kind, start=start, output=output, end=self.tokens[self.index - 1][2],
                               level=level, cursor=cursor))
        return dict(kind=kind, output=dict(tag=tag, level=depth, cursor=offset))

    def extract(self):
        self.words("# ! [ forbid ( unsafe_code ) ] mod field ; mod sequence ; use std :: io :: Write ;")
        self.words("fn terminal (")
        param = self.bind({"terminal", "field", "sequence", "usize"})
        self.words(": Result < usize , sequence :: Failure > ) -> ( u8 , u8 , usize ) { match")
        self.take(param)
        self.take("{")
        self.sites = []
        arms = []
        while self.word != "}":
            if len(arms) == 4:
                self.fail("too many match arms")
            arm = self.arm(param)
            if any(row["kind"] == arm["kind"] for row in arms):
                self.fail("duplicate result pattern")
            arms.append(arm)
        if len(arms) != 4:
            self.fail("non-exhaustive result patterns")
        self.words("} }")
        if self.word:
            self.fail("trailing match source")
        return arms


def project(source):
    if len(source) > r0.MAX_SOURCE:
        raise r0.SourceError("result source limit", r0.MAX_SOURCE, kind="INCONCLUSIVE")
    code, marker, body = source.partition(b"fn main()")
    require(marker and sha256(marker + body).hexdigest() == MAIN, "unreviewed result caller")
    parser = Patterns(code)
    return parser.extract(), parser.sites


def extract(source):
    return project(source)[0]


def trials(source):
    def edit(code, old, new):
        function, marker, caller = code.partition(b"fn main()")
        require(marker and function.count(old) == 1, "review pattern control site")
        return function.replace(old, new) + marker + caller

    yield "original", source
    success = b"        Ok(pos) => (4, 0, pos),\n"
    moved = edit(source, success, b"")
    yield "order", edit(moved, b"    }\n}\n", success + b"    }\n}\n")
    alias = edit(source, b"Ok(pos) => (4, 0, pos)", b"Ok(end_pos) => (4, 0, end_pos)")
    yield "aliases", edit(alias, b"depth,\n            offset,\n        }) => (2, depth, offset)",
                         b"offset: at,\n            depth: level,\n        }) => (2, level, at)")
    swapped = edit(source, b"Error::ShortHeader", b"Error::Temporary")
    swapped = edit(swapped, b"Error::ShortPayload", b"Error::ShortHeader")
    yield "swap", edit(swapped, b"Error::Temporary", b"Error::ShortPayload")
    yield "success", edit(source, b"Ok(pos) => (4, 0, pos)", b"Ok(_pos) => (4, 0, 0)")
    yield "level", edit(source, b"depth,\n            offset,\n        }) => (1, depth, offset)",
                        b"depth: _depth,\n            offset,\n        }) => (1, 0, offset)")
    yield "position", edit(source, b"offset,\n        }) => (2, depth, offset)",
                           b"offset: _offset,\n        }) => (2, depth, 0)")


def change(name, record):
    """Only the final six bytes may differ. Preserve all emitted views."""
    tag, level = record[-6:-4]
    tail = record[-4:]
    if name == "swap" and tag in (0, 2):
        tag = 2 - tag
    if name == "level" and tag == 1:
        level = 0
    if (name == "position" and tag == 2) or (name == "success" and tag == 4):
        tail = bytes(4)
    return record[:-6] + bytes((tag, level)) + tail


def decisions(programs):
    # All four-slot selections, including repeated constructors. Then check
    # arity, foreign discriminants and a field-event tag in terminal position.
    base = programs[0]
    require([arm["kind"] for arm in base] == list(range(4)), "review result pattern order")
    rows = list(programs)
    answers = [True, True, True, False, False, False, False]
    require(len(rows) == len(answers), "changed pattern trials")
    for choice in product(range(4), repeat=4):
        rows.append([base[i] for i in choice])
        answers.append(len(set(choice)) == 4)
    for count in range(4):
        rows.append(base[:count])
        answers.append(False)
    rows.extend([base + [base[0]], [base[0] | {"kind": 4}, *base[1:]],
                 [base[0] | {"output": base[0]["output"] | {"tag": 3}}, *base[1:]]])
    answers.extend([False] * 3)
    require(len(rows) == len(answers) == 270 and sum(answers) == 27, "pattern decision inventory")
    return canonical(rows), canonical(answers)


def prepare(files, subject):
    variants = dict(trials(files["repeated.rs"]))
    require(len(set(variants.values())) == len(variants) == 7, "duplicate pattern control")
    programs, sites = zip(*(project(code) for code in variants.values()))
    packet, expected = decisions(programs)
    require(len(packet) <= native.MAX_PACKET, "oversized pattern packet")
    cases = list(field_sequence.cases())
    records = [field_sequence.observe(depth, data) for depth, data in cases]
    serialized = b"".join(bytes((d,)) + len(s).to_bytes(4, "big") + s for d, s in cases)
    require(len(records) == field_sequence.COUNTS["cases"], "changed pattern corpus")
    original = b"".join(records)
    rust = {}
    counts = {}
    for name in variants:
        if name in ("original", "order", "aliases"):
            rust[name] = original
        else:
            changed = [change(name, record) for record in records]
            counts[name] = sum(a != b for a, b in zip(changed, records, strict=True))
            rust[name] = b"".join(changed)
    require(len(set(rust.values())) == 5 and all(counts.values()), "ineffective pattern control")
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/ResultKernel.lean", "lean/ResultPatterns.lean", "tools/result_patterns.py", "tools/sequence_program.py", "tools/r0.py")}
    inputs.update(sequence=canonical(subject), programs=packet, answers=expected, spans=canonical(sites),
                  cases=serialized, **variants)
    inputs.update({f"{name}.bin": data for name, data in rust.items()})
    details = dict(subject=subject, projection=replay.identity(inputs), decisions=270, accepted=27,
                   cases=len(records), mismatches=counts, expected=sha256(original).hexdigest(),
                   corpus=sha256(serialized).hexdigest())
    return variants, packet, expected, rust, details


def exercise(files, subject, work, stage, build, execute, run, data, transcript):
    variants, packet, expected, outputs, details = prepare(files, subject)
    require(outputs["original"] == transcript and sha256(data).hexdigest() == details["corpus"],
            "different sequence transcript")
    with phase(PHASE, **details):
        build("ResultKernel")
        require((work / "ResultKernel.lean").read_bytes() == (native.ROOT / "lean/ResultKernel.lean").read_bytes(),
                "changed pattern kernel")
        proof = stage("ResultPatterns")
        path = work / "patterns.json"
        path.write_bytes(packet)
        actual = execute(proof, cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == packet, "pattern decision mismatch")
        require((work / proof).read_bytes() == (native.ROOT / "lean" / proof).read_bytes(),
                "changed pattern proof")
        # sequence.rust already checked the original driver at both settings.
        rust = work / "patterns"
        rust.mkdir()
        sources = {"sequences.bin": data, "field.rs": files["field.rs"], "sequence.rs": files["sequence.rs"]}
        for name, raw in sources.items():
            (rust / name).write_bytes(raw)
        for label, code in variants.items():
            if label == "original":
                continue
            lines = code.decode("ascii").splitlines()
            answer = outputs[label]
            debug, optimized = a1.rust_outputs(run, rust, lines, len(answer))
            require(debug == optimized == answer, f"pattern transcript mismatch for {label}")
            require((rust / "__driver.rs").read_bytes() == code.removesuffix(b"\n")
                    and all((rust / name).read_bytes() == raw for name, raw in sources.items()),
                    "changed pattern inputs")
        require(prepare(files, subject)[-1] == details, "changed pattern scope")
    from tools import terminal_wire
    build("TerminalKernel")
    terminal_wire.exercise(files, details, packet, expected, work, stage, build, execute, run, data, transcript)
    print("Result pattern controls", details["mismatches"], flush=True)


def validate(observed):
    files, _, subject = field_sequence.subject_inputs(native.ROOT)
    expected = prepare(files, subject)[-1]
    require(canonical(observed.get(PHASE)) == canonical(expected), "missing or stale result patterns")
    for phase_name in field_sequence.PHASES:
        row = observed.get(phase_name)
        require(type(row) is dict and row.get("subject") == subject and row.get("expected") == expected["expected"]
                and row.get("corpus") == expected["corpus"],
                "unbound pattern transcript")
