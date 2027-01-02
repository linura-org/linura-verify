"""A14 transactional input cursor, nested payload validation and B2 publication."""

from collections import Counter
import json
import struct

from tools import a1, buffer_program, buffered_scanner as pipe, field_sequence, fixed_buffer
from tools import native, r0, replay, sequence_program, slice_source, whole_append
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.transfer"
RESULTS = ("short_header", "overflow", "short_payload", "inner_header", "inner_overflow",
           "inner_payload", "full", "committed")
EXPECTED = dict(cases=18457, pair=809, late_fault=126, retry=17522, committed=1744, full=2048,
                short_header=254, overflow=212, short_payload=108, inner_header=2692,
                inner_overflow=2798, inner_payload=27058)
FIELDS = ("scanTail", "zeroDepth", "copyTail", "consumeOnFull", "retain")
MUTATIONS = {
    "scanTail": (b"parse(frame.payload", b"parse(frame.rest"),
    "zeroDepth": (b", depth)", b", 0)"),
    "copyTail": (b"append(output, frame.payload)", b"append(output, frame.rest)"),
    "consumeOnFull": (b"return Err", b"*input = frame.rest;\n        return Err"),
    "retain": (b"    *input = frame.rest;\n", b""),
}


class Parser(sequence_program.Parser):
    """Resolve each use to a distinct typed local in a closed borrowed-call grammar."""

    def bind(self, role):
        name, start, end = self.take()
        if (not r0.NAME.fullmatch(name) or name in r0.EXCLUDED_NAMES or name in self.locals
                or name in ("append", "field", "sequence", "transfer", "fixed")):
            self.fail("unsupported transfer binding", "UNSUPPORTED")
        self.locals[name] = dict(role=role, span=[start, end], uses=[])
        return name

    def use(self, name):
        _, start, end = self.take(name)
        self.locals[name]["uses"].append([start, end])

    def tail(self):
        self.use(self.frame)
        self.take(".")
        tail = self.word == "rest"
        self.take("rest" if tail else "payload")
        return tail

    def advance(self):
        if self.word != "*":
            return False
        self.take()
        self.use(self.input)
        self.take("=")
        self.use(self.frame)
        self.words(". rest ;")
        return True

    def project(self):
        self.locals = {}
        self.words("""
            # ! [ forbid ( unsafe_code ) ] use crate :: append :: append ;
            use crate :: field ; use crate :: fixed :: Buffer ; use crate :: sequence ;
            # [ derive ( Debug ) ] pub enum Failure {
            Outer ( field :: Error ) , Nested ( sequence :: Failure ) , Full , }
        """)
        while self.word.startswith("/// "):
            self.take()
        self.words("pub fn transfer < const N : usize > (")
        self.input = self.bind("cursor")
        self.words(": & mut & [ u8 ] ,")
        output = self.bind("destination")
        self.words(": & mut Buffer < N > ,")
        depth = self.bind("depth")
        self.words(": u8 , ) -> Result < ( ) , Failure > { let")
        self.frame = self.bind("decoded")
        self.words("= field :: parse ( *")
        self.use(self.input)
        self.words(") . map_err ( Failure :: Outer ) ? ; sequence :: parse (")
        scan = self.tail()
        self.take(",")
        zero = self.word == "0"
        if zero:
            self.take()
        else:
            self.use(depth)
        self.words(") . end . map_err ( Failure :: Nested ) ? ; if ! append (")
        self.use(output)
        self.take(",")
        copy = self.tail()
        self.words(") {")
        consumed = self.advance()
        self.words("return Err ( Failure :: Full ) ; }")
        retain = not self.advance()
        self.words("Ok ( ( ) ) }")
        if self.word:
            self.fail("trailing transfer item")
        return dict(zip(FIELDS, (scan, zero, copy, consumed, retain), strict=True)), self.locals


def variants(source):
    yield "original", source
    for key, (before, after) in MUTATIONS.items():
        require(source.count(before) == 1, "changed transfer fault site")
        yield key, source.replace(before, after)
    # A systematic fresh name must preserve resolution, decisions and execution.
    yield "renamed", source.replace(b"input", b"cursor")


def step(capacity, depth, state, data, mode="original"):
    """Independent byte oracle. Keep faults relative to the nested sequence."""
    require(type(capacity) is int and capacity in pipe.CAPACITIES
            and type(state) is bytes and len(state) <= capacity and type(data) is bytes
            and type(depth) is int and 0 <= depth <= 255 and mode in ("original", "renamed", *FIELDS),
            "invalid frame transfer trial")
    if len(data) < 2:
        return (0, 0, 0), state, data
    stop = int.from_bytes(data[:2], "little") + 2
    if stop > 65535:
        return (1, 0, 0), state, data
    if stop > len(data):
        return (2, 0, 0), state, data
    body, rest = data[2:stop], data[stop:]
    _, (status, level, offset) = field_sequence.logical(
        0 if mode == "zeroDepth" else depth, rest if mode == "scanTail" else body)
    if status != 4:
        return (status + 3, level, offset), state, data
    payload = rest if mode == "copyTail" else body
    if len(state) + len(payload) > capacity:
        return (6, 0, 0), state, rest if mode == "consumeOnFull" else data
    return (7, 0, 0), state + payload, data if mode == "retain" else rest


def cases():
    frame = field_sequence.frame
    # Carry every existing nested input, including maximum-size frames.
    for i, (depth, data) in enumerate(field_sequence.cases()):
        cap = pipe.CAPACITIES[i % len(pipe.CAPACITIES)]
        used = (i // len(pipe.CAPACITIES)) % (min(cap, 4) + 1)
        body = frame(data) + frame(b"") if len(data) <= 65533 else data
        yield cap, depth, bytes(range(used)), body
    for cap in pipe.CAPACITIES:
        for used in range(cap + 1):
            initial = bytes(range(used))
            for raw in (b"", b"\x00", b"\xfe\xff", b"\xff\xff", b"\x01\x00",
                        frame(frame(b"x")) + frame(frame(b"y")), frame(b"\xfe\xff"),
                        frame(frame(b"\x01") + frame(b"")) + frame(b"")):
                yield cap, 1, initial, raw
            for second in (b"\x00", frame(b"\x01"), frame(frame(b"x" * cap))):
                yield cap, 0, initial, frame(frame(b"")) + second
            for n in range(2, cap + 3):
                yield cap, 0, initial, frame(frame(b"x" * (n - 2))) + frame(b"")
    for x in range(256):
        body = frame(bytes((x,)))
        yield 8, 0, b"\xaa", frame(body) + frame(body)
        yield 8, 1, b"", frame(frame(body) + bytes((x,))) + frame(b"")


def corpus():
    inputs = bytearray()
    outputs = {key: bytearray() for key in ("original", *FIELDS, "renamed")}
    counts = Counter()
    drift = Counter()
    for cap, depth, prior, data in cases():
        counts["cases"] += 1
        inputs.extend(struct.pack(">BBBI", cap, depth, len(prior), len(data)) + prior + data)
        for key, transcript in outputs.items():
            state, cursor = prior, data
            start = len(transcript)
            first = None
            for _ in range(2):
                previous = state, cursor
                result, state, cursor = step(cap, depth, state, cursor, key)
                tag, level, offset = result
                transcript.extend(struct.pack(">BBIIB", tag, level, offset, len(cursor), len(state)) + state)
                if key == "original":
                    counts[RESULTS[tag]] += 1
                    if tag != 7:
                        require((state, cursor) == previous, "partial transfer on failure")
                    if first is not None:
                        if first == 7:
                            counts["pair" if tag == 7 else "late_fault"] += 1
                        else:
                            require(state == prior and cursor == data and first == tag, "changed retry")
                            counts["retry"] += 1
                    first = tag
            if key != "original" and transcript[start:] != outputs["original"][baseline:]:
                drift[key] += 1
            if key == "original":
                baseline = start
    require(counts == EXPECTED, "changed transfer histories")
    require(set(drift) == set(FIELDS) and len(set(map(bytes, outputs.values()))) == 6
            and max(map(len, (inputs, *outputs.values()))) <= native.MAX_PACKET,
            "ineffective or oversized transfer controls")
    return bytes(inputs), {key: bytes(value) for key, value in outputs.items()}, dict(counts), dict(drift)

PROOFS = ("SliceBounds", "LengthField", "FixedBuffer", "BufferKernel", "WholeAppend",
          "FieldSequence", "SequenceFrames", "SliceKernel", "SequenceKernel", "LinkedKernel", "FrameTransfer")


def materials():
    root = native.ROOT
    files, _, _ = field_sequence.subject_inputs(root)
    caller = fixed_buffer.sources(root / "profiles/frame_transfer", ("transfer.rs", "driver.rs"))
    caller.update({k: files[k] for k in ("field.rs", "sequence.rs")})
    caller["fixed.rs"] = fixed_buffer.sources(root / "profiles/buffer")["fixed.rs"]
    caller["append.rs"] = whole_append.materials()["append.rs"]
    for name in PROOFS:
        caller[name + ".lean"] = (root / "lean" / (name + ".lean")).read_bytes()
    for module in ("frame_transfer", "whole_append", "sequence_program", "r0", "slice_source",
                   "buffer_program", "field_sequence", "a1", "native"):
        caller[module + ".py"] = (root / "tools" / (module + ".py")).read_bytes()
    caller["context"] = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return caller


def decisions(files, codes):
    decoders, decodes = zip(*slice_source.variants(files["field.rs"]))
    scanners, scans = zip(*sequence_program.trials(files["sequence.rs"]))
    buffers, stores = zip(*buffer_program.trials(files["fixed.rs"]))
    batches = dict(whole_append.variants(files["append.rs"]))
    layouts, bindings = [], {}
    for key, code in codes.items():
        client, names = Parser(code).project()
        require(client == {field: field == key for field in FIELDS}, "wrong transfer projection")
        layouts.append(client)
        bindings[key] = names
    parsers = dict(providers=[slice_source.Extractor(d, slice_source.FIELD).extract() for d in decoders],
                   callers=[sequence_program.Parser(s).extract() for s in scanners])
    packet = canonical(dict(parsers=parsers, buffers=[buffer_program.Parser(b).extract() for b in buffers],
                            batches=[b for _, b in batches.values()], callers=layouts))
    matrix = [[[[[key in ("original", "renamed") and d and s and b and w == "remaining"
                  for w in batches] for b in stores] for s in scans] for d in decodes] for key in codes]
    expected = canonical(matrix)
    require(expected.count(b"true") == 54 and expected.count(b"false") == 151146
            and max(len(packet), len(expected)) <= native.MAX_PACKET, "incomplete transfer matrix")
    return packet, expected, bindings


def prepare(upstream):
    files = materials()
    codes = dict(variants(files["transfer.rs"]))
    packet, expected, bindings = decisions(files, codes)
    data, outputs, counts, drift = corpus()
    pinned = dict(files, upstream=canonical(upstream), programs=packet, decisions=expected,
                  bindings=canonical(bindings), trials=data)
    scope = dict(subject=replay.identity(pinned), whole=upstream["subject"], callers=replay.identity(codes),
                 transcripts=replay.identity(outputs), accepted=54, programs=151200, changed=drift, **counts)
    return scope, files, packet, expected, codes, data, outputs


def exercise(upstream, work, stage, execute, run):
    with phase(PHASE) as details:
        scope, files, packet, expected, codes, data, outputs = prepare(upstream)
        details.update(scope)
        path = work / "transfer.json"
        path.write_bytes(packet)
        module = stage("FrameTransfer")

        def check():
            require(path.read_bytes() == packet and all((work / (name + ".lean")).read_bytes()
                    == files[name + ".lean"] for name in PROOFS), "changed transfer proof input")

        check()
        require(execute(module, cwd=work, limit=len(expected)) == expected, "wrong transfer decisions")
        rust = work / "frame-transfer"
        rust.mkdir()
        sources = {k: files[k] for k in ("fixed.rs", "field.rs", "sequence.rs", "append.rs")}
        sources["frames.bin"] = data
        for name, raw in sources.items():
            (rust / name).write_bytes(raw)
        driver = files["driver.rs"]
        for key, code in codes.items():
            (rust / "transfer.rs").write_bytes(code)
            answer = outputs[key]
            debug, optimized = a1.rust_outputs(run, rust, driver.decode("ascii").split("\n"), len(answer))
            require(debug == optimized == answer, f"wrong transfer transcript for {key}")
            staged = {**sources, "transfer.rs": code, "__driver.rs": driver}
            require(all((rust / name).read_bytes() == raw for name, raw in staged.items()),
                    "changed transfer fixture")
        check()
        require(materials() == files, "changed transfer inputs")


def validate(observed, whole):
    expected = prepare(whole)[0]
    require(canonical(observed.get(PHASE)) == canonical(expected)
            and canonical(observed.get(whole_append.PHASE)) == canonical(whole), "stale transfer evidence")
