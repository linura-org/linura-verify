"""B2. Whole-batch preflight, publication, retry and nested field consumption."""

from collections import Counter
import json
import re
import struct

from tools import a1, buffer_program, buffered_scanner as pipe, field_sequence, fixed_buffer
from tools import linked_scanner, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.whole"
GUARDS = {
    "remaining": b"batch.len() > N - buffer.as_slice().len()",
    "strict": b"batch.len() >= N - buffer.as_slice().len()",
    "total": b"batch.len() > N",
    "unchecked": b"false",
}
ITER = b"batch.iter()"


class Parser(buffer_program.Parser):
    token = re.compile(rb"/// [\x20-\x7e]*|" + buffer_program.TOKEN.pattern + rb"|-")

    def project(self):
        self.words("# ! [ forbid ( unsafe_code ) ] use crate :: fixed :: Buffer ;")
        while self.word.startswith("/// "):
            self.take()
        self.words("""
            pub fn append < const N : usize > ( buffer : & mut Buffer < N > ,
            batch : & [ u8 ] ) -> bool { if
        """)
        if self.word == "false":
            self.take()
            guard = "unchecked"
        else:
            self.words("batch . len ( )")
            strict = self.word == ">="
            self.take(">=" if strict else ">")
            self.take("N")
            if not strict and self.word == "{":
                guard = "total"
            else:
                self.words("- buffer . as_slice ( ) . len ( )")
                guard = "strict" if strict else "remaining"
        self.words("{ return false ; } for & byte in batch . iter ( )")
        forward = self.word != "."
        if not forward:
            self.words(". rev ( )")
        self.words("{ if buffer . push ( byte ) . is_err ( ) { return false ; } } true }")
        if self.word:
            self.fail("unexpected whole-append item")
        return dict(guard=guard, forward=forward)


def variants(source):
    require(source.count(GUARDS["remaining"]) == source.count(ITER) == 1, "changed whole-append sites")
    for guard, condition in GUARDS.items():
        candidate = source.replace(GUARDS["remaining"], condition)
        for forward in (True, False):
            code = candidate if forward else candidate.replace(ITER, ITER + b".rev()")
            layout = Parser(code).project()
            require(layout == dict(guard=guard, forward=forward), "wrong whole-append projection")
            yield guard + ("" if forward else "-reverse"), (code, layout)


def cases():
    # Keep every scanner input, with a split that leaves varying space.
    for i, (cap, depth, data) in enumerate(pipe.cases()):
        cut = min(len(data), (i // len(pipe.CAPACITIES)) % (cap + 1))
        yield cap, depth, (data[:cut], data[cut:], b"\x00\x00")
    # Every current size and next size up to two beyond capacity. Retry
    # with exactly the original free space after a possible refusal.
    for cap in pipe.CAPACITIES:
        for used in range(cap + 1):
            for size in range(cap + 3):
                first = bytes(range(used))
                attempt = bytes((255 - i for i in range(size)))
                yield cap, size % 4, (first, attempt, bytes(cap - used))
    for byte in range(256):
        field = field_sequence.frame(bytes([byte]))
        yield 4, 0, (b"\x00\x00", field, b"\x00\x00")
        yield 8, 1, (field_sequence.frame(field), b"\xff" * 4, field)


def history(cap, depth, batches, guard="remaining", forward=True):
    """Model each transition on immutable byte strings, independent of the push loop."""
    require(type(cap) is int and cap in pipe.CAPACITIES and type(depth) is int and 0 <= depth < 256
            and type(batches) is tuple and len(batches) == 3 and all(type(b) is bytes for b in batches)
            and guard in GUARDS and type(forward) is bool, "malformed whole-append case")
    state = b""
    for batch in batches:
        available = cap - len(state)
        allowed = {"remaining": len(batch) <= available, "strict": len(batch) < available,
                   "total": len(batch) <= cap, "unchecked": True}[guard]
        if allowed:
            state += (batch if forward else batch[::-1])[:available]
        yield allowed and len(batch) <= available, state, field_sequence.observe(depth, state)


def corpus(layouts):
    inputs = bytearray()
    outputs = {key: bytearray() for key in layouts}
    counts = Counter()
    changes = {key: Counter() for key in layouts if key != "remaining"}
    for cap, depth, batches in cases():
        counts["cases"] += 1
        inputs.extend(struct.pack(">BBIII", cap, depth, *map(len, batches)))
        inputs.extend(b"".join(batches))
        baseline = list(history(cap, depth, batches))
        counts["refused"] += sum(not ok for ok, _, _ in baseline)
        counts["retry"] += not baseline[1][0] and baseline[2][0] and bool(batches[2])
        for key, layout in layouts.items():
            rows = history(cap, depth, batches, **layout) if key != "remaining" else baseline
            previous = b""
            for (ok, view, report), (expected, prior, original) in zip(rows, baseline, strict=True):
                outputs[key].extend(bytes((ok, len(view))) + view + report)
                if key != "remaining":
                    changes[key]["status"] += ok != expected
                    changes[key]["view"] += view != prior
                    changes[key]["silent"] += ok == expected and report != original
                    changes[key]["leaked"] += not ok and view != previous
                previous = view
    require(len(layouts) == 8 and len(set(map(bytes, outputs.values()))) == len(layouts)
            and max(map(len, (inputs, *outputs.values()))) <= native.MAX_PACKET,
            "incomplete or oversized whole-append corpus")
    require(counts == dict(cases=18070, refused=20763, retry=3418)
            and all(row["silent"] for row in changes.values())
            and not changes["remaining-reverse"]["status"]
            and all(changes[key]["leaked"] for key in ("total", "unchecked")),
            "ineffective whole-append controls")
    return bytes(inputs), {k: bytes(data) for k, data in outputs.items()}, dict(counts), changes

def materials():
    inputs = fixed_buffer.sources(native.ROOT / "profiles/whole_append", ("append.rs", "scan.rs"))
    for name in ("tools/whole_append.py", "lean/WholeAppend.lean", "lean/WholeAppendTests.lean"):
        inputs[name] = (native.ROOT / name).read_bytes()
    return inputs


def prepare(files, pipeline, matrix, builds, base):
    inputs = materials()
    codes, layouts = {}, {}
    for key, (code, layout) in variants(inputs["append.rs"]):
        codes[key], layouts[key] = code, layout
    fixed, selector = builds["published"]
    providers = json.loads(pipeline)["buffers"]
    checked = json.loads(matrix)[0]
    # The first client and decoder/scanner pair are the reviewed ones.
    # Require the identical buffer ordering in both decision matrices.
    packet = canonical(dict(buffers=providers, callers=list(layouts.values())))
    decisions = []
    for (provider, valid), entry, row in zip(buffer_program.trials(fixed), providers, checked, strict=True):
        require(buffer_program.Parser(provider).extract() == entry and row[0][0] is valid,
                "detached whole-append provider")
        decisions.append([valid and key == "remaining" for key in codes])
    require(len(decisions) == 15 and sum(map(sum, decisions)) == 3 and decisions[0][0]
            and len(packet) <= native.MAX_PACKET, "incomplete whole-append matrix")
    expected = canonical(decisions)
    data, outputs, counts, changes = corpus(layouts)
    sources = {"batches.bin": data, "fixed.rs": fixed, "input.rs": selector,
               "field.rs": files["field.rs"], "sequence.rs": files["sequence.rs"]}
    bindings = dict(inputs, **sources, pipeline=pipeline, accepted=matrix, request=packet, decisions=expected,
                    upstream=canonical(base))
    scope = dict(subject=replay.identity(bindings), callers=replay.identity(codes),
                 transcripts=replay.identity(outputs), buffered=base["subject"], controls=changes, **counts)
    return scope, inputs, packet, expected, sources, codes, outputs


def exercise(files, pipeline, matrix, builds, base, work, stage, execute, run):
    with phase(PHASE) as details:
        scope, inputs, packet, expected, sources, codes, outputs = prepare(files, pipeline, matrix, builds, base)
        details.update(scope)
        path = work / "append.json"
        path.write_bytes(packet)
        module = stage("WholeAppendTests")

        def check():
            require(path.read_bytes() == packet and (work / "pipeline.json").read_bytes() == pipeline
                    and all((work / name).read_bytes() == inputs["lean/" + name]
                            for name in ("WholeAppend.lean", module)), "changed whole-append proof input")

        check()
        require(execute(module, cwd=work, limit=len(expected)) == expected, "wrong whole-append decisions")
        rust = work / "whole-append"
        rust.mkdir()
        for name, raw in sources.items():
            (rust / name).write_bytes(raw)
        driver = inputs["scan.rs"]
        for key, code in codes.items():
            (rust / "append.rs").write_bytes(code)
            answer = outputs[key]
            debug, optimized = a1.rust_outputs(run, rust, driver.decode("ascii").split("\n"), len(answer))
            require(debug == optimized == answer, f"wrong whole-append result for {key}")
            staged = {**sources, "append.rs": code, "__driver.rs": driver}
            require(all((rust / name).read_bytes() == raw for name, raw in staged.items()),
                    "changed whole-append fixture")
        check()
        require(materials() == inputs and pipe.current() == base, "changed whole-append scope")
    from tools import frame_transfer
    frame_transfer.exercise(scope, work, stage, execute, run)


def current():
    files, _, subject = field_sequence.subject_inputs(native.ROOT)
    packet, decisions, _, _, links = linked_scanner.prepare(files, subject)
    request, expected, _, _, builds, _, base = pipe.prepare(files, packet, decisions, links)
    return prepare(files, request, expected, builds, base)[0], base


def validate(observed):
    scope, base = current()
    require(canonical(observed.get(PHASE)) == canonical(scope)
            and canonical(observed.get(pipe.PHASE)) == canonical(base), "stale whole-append evidence")
    return scope
