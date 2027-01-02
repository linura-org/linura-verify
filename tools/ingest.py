"""A14 · Bind a bytewise ingestion loop and its two separately borrowed results."""

from collections import Counter
import json
import re

from tools import a1, buffer_program, buffered_scanner, field_sequence, fixed_buffer
from tools import linked_scanner, native, replay, sequence_frames, sequence_program, shared_views
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.ingest"
VALID = ("feed", "iterator", "inverted", "locals")
MODULES = ("SliceBounds", "LengthField", "FixedBuffer", "BufferKernel", "FieldSequence",
           "SequenceFrames", "SliceKernel", "SequenceKernel", "LinkedKernel", "Ingest")


class Parser(sequence_program.Parser):
    """Resolve local, lifetime and return roles in the closed, safe caller fragment."""

    def lifetime(self):
        end = self.take("'")[2]
        if self.tokens[self.index][1] != end:
            self.fail("disconnected lifetime")

    def bind(self, role, *, lifetime=False):
        if lifetime:
            self.lifetime()
        if role == "capacity":
            if not re.fullmatch("[A-Z][A-Z_0-9]*", self.word):
                self.fail("unsupported const parameter", "UNSUPPORTED")
            name, start, stop = self.take()
        else:
            name, start, stop = self.name()
        if name in {"feed", "sequence", "fixed", "usize"} or name in self.names.values():
            self.fail("ambiguous ingestion binding", "UNSUPPORTED")
        self.names[role] = name
        self.sites[role] = [[start, stop]]

    def use(self, role, *, lifetime=False):
        if lifetime:
            self.lifetime()
        _, start, stop = self.take(self.names[role])
        self.sites[role].append([start, stop])

    def signature(self):
        self.names, self.sites = {}, {}
        self.words("# ! [ forbid ( unsafe_code ) ] use crate :: { fixed :: Buffer , sequence } ;")
        self.words("pub fn feed <")
        self.bind("store", lifetime=True)
        self.take(",")
        self.bind("batch", lifetime=True)
        self.words(", const")
        self.bind("capacity")
        self.words(": usize > (")
        self.bind("receiver")
        self.words(": &")
        self.use("store", lifetime=True)
        self.words("mut Buffer <")
        self.use("capacity")
        self.words("> ,")
        self.bind("source")
        self.words(": &")
        self.use("batch", lifetime=True)
        self.words("[ u8 ] ,")
        self.bind("limit")
        self.words(": u8 , ) -> ( sequence :: Report <")
        self.use("store", lifetime=True)
        self.words("> , &")
        self.use("batch", lifetime=True)
        self.words("[ u8 ] ) {")

    def extract(self):
        self.signature()
        self.words("let mut")
        self.bind("cursor")
        self.take("=")
        start = self.number()
        self.words("; for &")
        self.bind("element")
        self.take("in")
        self.use("source")
        backwards = False
        if self.word == ".":
            self.words(". iter ( )")
            backwards = self.word == "."
            if backwards:
                self.words(". rev ( )")
        self.words("{ if")
        inverted = self.word == "!"
        if inverted:
            self.take()
        self.use("receiver")
        self.words(". push (")
        if self.word == self.names["element"]:
            self.use("element")
            value = "incoming"
        else:
            value = {"byte": {"n": self.number()}}
        self.words(") .")
        if self.word not in ("is_err", "is_ok"):
            self.fail("unresolved push outcome", "UNSUPPORTED")
        stop = (self.take()[0] == "is_err") != inverted
        self.words("( ) { break ; }")
        self.use("cursor")
        self.take("+=")
        step = self.number()
        self.words("; }")
        depth, suffix = self.results()
        self.take("}")
        if self.word:
            self.fail("trailing ingestion source", "UNSUPPORTED")
        return dict(backwards=backwards, start=start, value=value, breakOnErr=stop,
                    step=step, depth=depth, suffix=suffix)

    def scan(self):
        self.words("sequence :: parse (")
        self.use("receiver")
        self.words(". as_slice ( ) ,")
        if self.word == self.names["limit"]:
            self.use("limit")
            depth = None
        else:
            depth = self.number()
        self.take(")")
        return depth

    def retry(self):
        self.take("&")
        self.use("source")
        self.take("[")
        suffix = self.word != ".."
        if not suffix:
            self.take()
        self.use("cursor")
        if suffix:
            self.take("..")
        self.take("]")
        return suffix

    def results(self):
        # Resolve one optional local per returned value. Both computations
        # read immutable views after the loop. No intervening writes.
        bound = {}
        while self.word == "let":
            self.take()
            if self.index + 2 >= len(self.tokens):
                self.fail("incomplete result binding")
            role = "tail" if self.tokens[self.index + 2][0] == "&" else "report"
            if role in bound:
                self.fail("repeated result effect", "UNSUPPORTED")
            self.bind(role)
            self.take("=")
            bound[role] = self.retry() if role == "tail" else self.scan()
            self.take(";")
        self.take("(")
        for role, parse in (("report", self.scan), ("tail", self.retry)):
            if role in bound:
                self.use(role)
            else:
                bound[role] = parse()
            self.take("," if role == "report" else ")")
        return bound["report"], bound["tail"]


def variants(source):
    def edit(site, change):
        require(source.count(site) == 1, "review ingestion control site")
        return source.replace(site, change)

    return {
        "feed": source,
        "iterator": edit(b"in input {", b"in input.iter() {").replace(b"byte", b"value").replace(b"N", b"CAP"),
        "inverted": edit(b"buffer.push(byte).is_err()", b"!buffer.push(byte).is_ok()"),
        "locals": edit(b"(sequence::parse(buffer.as_slice(), depth), &input[used..])",
                       b"let pending = &input[used..];\n"
                       b"    let seen = sequence::parse(buffer.as_slice(), depth);\n"
                       b"    (seen, pending)"),
        "backwards": edit(b"in input {", b"in input.iter().rev() {"),
        "value": edit(b"push(byte)", b"push(0)"),
        "breakOnErr": edit(b"is_err()", b"is_ok()"),
        "step": edit(b"used += 1", b"used += 0"),
        "depth": edit(b"as_slice(), depth", b"as_slice(), 0"),
        "suffix": edit(b"used..", b"..used"),
        # This one can panic on empty input. Type-check and reject it
        # structurally without treating a runtime error as a valid witness.
        "start": edit(b"used = 0", b"used = 1"),
    }


def project(codes):
    programs, uses = [], {}
    for name, code in codes.items():
        parser = Parser(code)
        program = parser.extract()
        uses[name] = parser.sites
        if programs:
            diff = [k for k in program if program[k] != programs[0][k]]
            require(diff == ([name] if name in program else []), "wrong ingestion control effect")
        programs.append(program)
    require(len(set(codes.values())) == 11 and set(codes) == {*VALID, *programs[0]},
            "missing ingestion control")
    return programs, uses


def cases():
    # Keep every existing buffered scanner trial and split it into prior
    # published state and newly offered bytes, including incomplete headers.
    for i, (cap, depth, data) in enumerate(buffered_scanner.cases()):
        pivot = i % (min(cap, len(data)) + 1)
        yield cap, depth, data[:pivot], data[pivot:]
    for cap in buffered_scanner.CAPACITIES:
        for pivot in range(cap + 1):
            for delta in (-1, 0, 1, 2):
                size = max(0, cap - pivot + delta)
                yield cap, 2, bytes(pivot), bytes(range(size))
    # Rejection on one incomplete message, followed by two distinct suffixes.
    for last in (b"a", b"b"):
        yield 4, 1, b"\x00\x00", b"\x01\x00" + last


def observe(cap, depth, prior, data, mode):
    require(len(prior) <= cap, "invalid initial state")
    if mode == "backwards":
        data = data[::-1]
    elif mode == "value":
        data = bytes(len(data))
    elif mode == "depth":
        depth = 0
    elif mode not in ("feed", "step", "suffix", "breakOnErr"):
        raise ValueError("unmodeled feed control")
    available = cap - len(prior)
    used = min(available, len(data))
    published = prior + data[:used]
    if mode == "breakOnErr":
        published = prior + data[:min(available, 1)]
        used = 0 if available else len(data)
    if mode == "step":
        used = 0
    offset, size = (0, used) if mode == "suffix" else (used, len(data) - used)
    report = field_sequence.observe(depth, published)
    peak, _, _ = sequence_frames.pressure(depth, report)
    require(peak <= min(depth, len(published) // 2), "impossible ingestion budget")
    return (offset.to_bytes(4, "little") + size.to_bytes(4, "little")
            + report + bytes([peak, len(published)]) + published)


def corpus():
    packet = bytearray()
    outputs = {key: bytearray() for key in ("feed", "backwards", "value", "depth", "breakOnErr", "step", "suffix")}
    counts = Counter()
    changes = Counter()
    for cap, depth, prior, data in cases():
        packet.extend(bytes([cap, depth, len(prior)]) + len(data).to_bytes(4, "big") + prior + data)
        counts["cases"] += 1
        counts["prior"] += bool(prior)
        counts["refusal"] += len(prior) + len(data) > cap
        counts["partial"] += 0 < cap - len(prior) < len(data)
        counts["attempts"] += min(cap - len(prior) + 1, len(data))
        baseline = observe(cap, depth, prior, data, "feed")
        outputs["feed"].extend(baseline)
        # The published length and bytes follow the single peak byte.
        peak = baseline[-(2 + min(cap, len(prior) + len(data)))]
        counts["with_frames"] += peak > 0
        counts["peak"] = max(counts["peak"], peak)
        for key in tuple(outputs)[1:]:
            answer = observe(cap, depth, prior, data, key)
            outputs[key].extend(answer)
            changes[key] += answer != baseline
    require(counts == dict(cases=16457, prior=12948, partial=1949, refusal=10475,
                           attempts=22987, peak=2, with_frames=1174), "incomplete ingestion coverage")
    require(all(changes.values()) and max(map(len, (packet, *outputs.values()))) <= native.MAX_PACKET,
            "ineffective or oversized ingestion comparison")
    return bytes(packet), {k: bytes(v) for k, v in outputs.items()}, dict(counts), dict(changes)


BASE = """#![forbid(unsafe_code)]
mod fixed;
mod feed;
mod field;
mod sequence;
pub fn check() {
    let mut buffer = fixed::Buffer::<4>::new();
    let input = vec![0u8, 0, 1, 0, 42];
    let (report, rest) = feed::feed(&mut buffer, &input, 2);
"""
LOANS = {
    "keep_tail": BASE + """    drop(report);
    let _ = buffer.push(0);
    assert_eq!(rest, &[42]);
}
""",
    "keep_report": """pub fn independent() {
    let mut buffer = fixed::Buffer::<4>::new();
    let input = vec![0u8, 0, 1, 0, 42];
    let (report, _) = feed::feed(&mut buffer, &input, 2);
    drop(input);
    assert_eq!(report.fields.len(), 1);
}""",
    "E0499": BASE + """    let _ = buffer.push(0);
    drop((report, rest));
}""",
    "E0505": BASE + """    drop(input);
    drop((report, rest));
}""",
}


def loan_cases():
    # Keep both legal borrow orders in one crate. Capture the precise
    # compiler inputs once so scope generation and execution agree.
    require(type(LOANS) is dict, "invalid ingestion loan controls")
    parts = LOANS.copy()
    require(tuple(parts) == ("keep_tail", "keep_report", "E0499", "E0505")
            and all(type(code) is str and code.strip() for code in parts.values())
            and len(set(parts.values())) == 4, "incomplete ingestion loan controls")
    return {"valid": parts["keep_tail"] + parts["keep_report"],
            "E0499": parts["E0499"], "E0505": parts["E0505"]}


def rejection(status, raw, label):
    require(status == 1 and label in ("E0499", "E0505"), "unexpected ingestion control failure")
    shared_views.check_diagnostic(raw, label, 10)


def prepare(files, packet, decisions, links):
    loans = loan_cases()
    fixture = fixed_buffer.FIXTURE
    buffers = fixed_buffer.fixture_sources(fixture, ())
    owner = fixed_buffer.subject(fixed_buffer.fixture_inputs(fixture, native.ROOT), buffers)
    _, projected, approved, storage = buffer_program.prepare(buffers["fixed.rs"], owner)
    actual = fixed_buffer.sources(native.ROOT / "profiles/ingest", ("feed.rs", "replay.rs"))
    codes = variants(actual["feed.rs"])
    programs, uses = project(codes)
    request = canonical(dict(clients=programs, buffers=json.loads(projected), parsers=json.loads(packet)))
    matrix = [[[[name in VALID and accept and pair for pair in row]
                for row in json.loads(decisions)] for accept in json.loads(approved)] for name in codes]
    flat = [v for client in matrix for section in client for row in section for v in row]
    expected = canonical(matrix)
    require(len(flat) == 29700 and flat[0] and sum(flat) == 108 and
            max(len(request), len(expected)) <= native.MAX_PACKET, "incomplete ingestion programs")
    data, answers, counts, changes = corpus()
    crate = {"fixed.rs": buffers["fixed.rs"], "sequence.rs": files["sequence.rs"],
             "field.rs": files["field.rs"], "requests.bin": data}
    proofs = {name + ".lean": (native.ROOT / "lean" / (name + ".lean")).read_bytes() for name in MODULES}
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("tools/ingest.py", "tools/shared_views.py", "tools/sequence_program.py",
               "tools/buffered_scanner.py", "tools/linked_scanner.py", "tools/suite.py",
               "tools/sequence_frames.py")}
    inputs.update(crate, **proofs, **actual, request=request, expected=expected,
                  loans=canonical(loans), bindings=canonical(uses),
                  links=canonical(links), buffer=canonical(storage))
    inputs.update({"code/" + k: v for k, v in codes.items()})
    inputs.update({"answer/" + k: v for k, v in answers.items()})
    scope = dict(subject=replay.identity(inputs), links=links["subject"], buffer=storage["projection"],
                 counts=counts, changed=changes, programs=len(flat), matched=sum(flat),
                 bindings=len(uses["feed"]), references=sum(len(v) - 1 for v in uses["feed"].values()),
                 loan_controls=list(loans))
    return request, expected, proofs, crate, actual["replay.rs"], codes, answers, loans, scope


def selected():
    files, _, subject = field_sequence.subject_inputs(native.ROOT)
    packet, decisions, _, _, links = linked_scanner.prepare(files, subject)
    return files, packet, decisions, links


def current():
    return prepare(*selected())[-1]


def check_link(files, packet, decisions, links):
    reviewed, terms, verdicts, identity = selected()
    require(files == reviewed and packet == terms and decisions == verdicts
            and canonical(links) == canonical(identity), "detached ingestion parser")


def validate(observed):
    expected = current()
    require(canonical(observed.get(PHASE)) == canonical(expected), "missing or stale ingestion evidence")
    for name, field, key in ((linked_scanner.PHASE, "subject", "links"),
                             ("buffer.correspondence", "projection", "buffer")):
        row = observed.get(name)
        require(type(row) is dict and row.get(field) == expected[key], "unbound ingestion dependency")


def check_proofs(work, proofs):
    require(set(proofs) == {name + ".lean" for name in MODULES}, "incomplete ingestion proof closure")
    for name, source in proofs.items():
        path = work / name
        require(path.is_file() and not path.is_symlink() and path.read_bytes() == source,
                "changed ingestion proof")


def exercise(files, packet, decisions, links, work, stage, execute, run, env):
    with phase(PHASE) as details:
        check_link(files, packet, decisions, links)
        request, expected, proofs, crate, driver, codes, answers, loans, scope = prepare(files, packet, decisions, links)
        details.update(scope)
        path = work / "ingest.json"
        path.write_bytes(request)
        module = stage("Ingest")
        check_proofs(work, proofs)
        result = execute(module, cwd=work, limit=len(expected))
        check_proofs(work, proofs)
        require(path.read_bytes() == request and result == expected, "ingestion matrix disagreement")
        rust = work / "ingest"
        rust.mkdir()
        for key, raw in crate.items():
            (rust / key).write_bytes(raw)
        lines = driver.decode("ascii").splitlines()
        for name, source in codes.items():
            (rust / "feed.rs").write_bytes(source)
            if name == "start":
                run("rustc", "--edition=2024", "--target", native.HOST, "--emit=metadata", "__driver.rs",
                    "-C", "overflow-checks=yes", cwd=rust)
            else:
                answer = answers["feed" if name in VALID else name]
                debug, optimized = a1.rust_outputs(run, rust, lines, len(answer))
                require(debug == optimized == answer, f"wrong ingestion transcript for {name}")
                if name == "feed":
                    shared_views.compile_cases(rust, env, loans, rejection)
            require((rust / "feed.rs").read_bytes() == source
                    and (rust / "__driver.rs").read_bytes() == "\n".join(lines).encode("ascii")
                    and all((rust / key).read_bytes() == raw for key, raw in crate.items()),
                    "changed ingestion inputs")
        require(current() == scope, "changed ingestion scope")
        print("Ingestion " + json.dumps(scope, sort_keys=True), flush=True)
