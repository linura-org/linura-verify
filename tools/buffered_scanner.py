"""Compose B2, A13 and A14 on the selected post-push input."""

from collections import Counter
import json

from tools import a1, buffer_program, field_sequence, fixed_buffer, linked_scanner, native, replay, sequence_program
from tools import sequence_frames
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.buffered"
CAPACITIES = (0, 1, 2, 4, 8, 32)


def project(source):
    parser = sequence_program.Parser(source)
    parser.words("""
        # ! [ forbid ( unsafe_code ) ] use crate :: fixed :: Buffer ;
        pub fn select < ' a , const N : usize > (
          _buffer : & ' a Buffer < N > , _batch : & ' a [ u8 ] ) -> & ' a [ u8 ] {
    """)
    published = parser.word == "_buffer"
    parser.words("_buffer . as_slice ( )" if published else "_batch")
    parser.take("}")
    if parser.word:
        parser.fail("trailing input selection")
    return published


def cases():
    # Keep every existing scanner case and vary the available space.
    for i, (depth, data) in enumerate(field_sequence.cases()):
        yield CAPACITIES[i % len(CAPACITIES)], depth, data
    # Hold a single nested frame constant across the acceptance boundary.
    frame = field_sequence.frame
    for capacity in CAPACITIES:
        for data in (frame(frame(b"")), frame(frame(b"x")) + frame(b""), frame(b"\xfe\xff"),
                     frame(frame(b"") + b"\x01"), b"\x02\x00*"):
            for extra in (b"", b"\x01\x00", b"\xff\xff"):
                yield capacity, 1, data + extra


def observe(capacity, depth, data, mode):
    prefix = data[:capacity]
    rejected = len(data) - len(prefix)
    if mode == "spare":
        prefix = prefix.ljust(capacity, b"\0")
    elif mode == "overwrite" and rejected and prefix:
        prefix = prefix[:-1] + data[-1:]
    elif mode not in ("published", "attempted", "overwrite"):
        raise ValueError("unknown scan control")
    selected = data if mode == "attempted" else prefix
    return (rejected.to_bytes(4, "little") + bytes([len(prefix)]) + prefix
            + field_sequence.observe(depth, selected))


def pressure(depth, record, size):
    """The selected bytes can differ from both published and attempted lengths."""
    require(len(record) >= 5 and size >= 0, "missing buffered frame prefix")
    report = record[5 + record[4]:]
    peak, _, _ = sequence_frames.pressure(depth, report)
    require(peak <= min(depth, size // 2), "impossible buffered frame peak")
    return peak


def corpus():
    inputs = bytearray()
    outputs = {mode: bytearray() for mode in ("published", "attempted", "spare", "overwrite")}
    changed = {mode: 0 for mode in outputs if mode != "published"}
    budget = Counter()
    trials = rejected = 0
    for capacity, depth, data in cases():
        trials += 1
        rejected += len(data) > capacity
        inputs.extend(bytes((capacity, depth)) + len(data).to_bytes(4, "big") + data)
        ideal = observe(capacity, depth, data, "published")
        peak = pressure(depth, ideal, min(len(data), capacity))
        outputs["published"].extend(ideal)
        outputs["published"].append(peak)
        budget["one_short"] += peak > 0
        budget["fault_with_frames"] += peak > 0 and ideal[-6] != 4
        budget["full_with_frames"] += peak > 0 and len(data) > capacity
        for mode in changed:
            result = observe(capacity, depth, data, mode)
            changed[mode] += result != ideal
            selected = len(data) if mode == "attempted" else result[4]
            alternative = pressure(depth, result, selected)
            budget[mode] += alternative != peak
            outputs[mode].extend(result)
            outputs[mode].append(alternative)
    require(trials == field_sequence.COUNTS["cases"] + 90 and all(changed.values())
            and max(map(len, (inputs, *outputs.values()))) <= native.MAX_PACKET, "incomplete buffered corpus")
    require(budget == dict(one_short=989, fault_with_frames=893, full_with_frames=362,
                           attempted=1004, spare=23, overwrite=120), "buffered budget drift")
    return bytes(inputs), {mode: bytes(raw) for mode, raw in outputs.items()}, trials, rejected, changed, dict(budget)


def prepare(files, packet, decisions, links):
    fixture = fixed_buffer.FIXTURE
    buffers = fixed_buffer.fixture_sources(fixture, ())
    subject = fixed_buffer.subject(fixed_buffer.fixture_inputs(fixture, native.ROOT), buffers)
    codes, programs, answers, projection = buffer_program.prepare(buffers["fixed.rs"], subject)
    rust = fixed_buffer.sources(native.ROOT / "profiles/buffered", ("replay.rs", "input.rs"))
    selector = rust["input.rs"]
    other = selector.replace(b"_buffer.as_slice()", b"_batch")
    clients = list(map(project, (selector, other)))
    require(clients == [True, False], "changed buffer input controls")
    request = canonical(dict(clients=clients, buffers=json.loads(programs), parsers=json.loads(packet)))
    matrix = [[[[use and ok and pair for pair in row] for row in json.loads(decisions)]
               for ok in json.loads(answers)] for use in clients]
    flat = [value for plane in matrix for section in plane for row in section for value in row]
    require(len(flat) == 5400 and sum(flat) == 27 and flat[0] and len(request) <= native.MAX_PACKET,
            "incomplete buffered program inventory")
    expected = canonical(matrix)
    data, outputs, trials, rejected, changed, budget = corpus()
    _, overwrite = fixed_buffer.controls(buffers["fixed.rs"])
    require(b"&self.bytes[..N]" in codes[5], "changed spare-byte control")
    builds = {"published": (codes[0], selector), "attempted": (codes[0], other),
              "spare": (codes[5], selector), "overwrite": (overwrite, selector)}
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/BufferedScanner.lean", "lean/WholeAppend.lean", "lean/FrameLimit.lean", "tools/buffered_scanner.py")}
    frames = sequence_frames.sources(native.ROOT)
    require(files["field.rs"] == frames["field.rs"], "detached frame decoder")
    inputs.update(frames=canonical(replay.identity(frames)), request=request, expected=expected, cases=data, buffer=canonical(projection),
                  links=canonical(links), **rust, **files, **outputs)
    for name, (source, client) in builds.items():
        inputs.update({name + "/fixed": source, name + "/input": client})
    details = dict(subject=replay.identity(inputs), links=links["subject"], buffer=projection["projection"],
                   trials=trials, rejecting_batches=rejected, changed=changed,
                   budget=budget, frames=replay.identity(frames), programs=len(flat), matched=sum(flat))
    return request, expected, data, outputs, builds, rust["replay.rs"], details


def exercise(files, packet, decisions, links, work, stage, build, execute, run):
    with phase(PHASE) as details:
        request, expected, data, outputs, builds, harness, scope = prepare(files, packet, decisions, links)
        details.update(scope)
        build("FixedBuffer")
        build("BufferKernel")
        build("WholeAppend")
        build("SequenceFrames")
        build("FrameLimit")
        path = work / "pipeline.json"
        path.write_bytes(request)
        module = stage("BufferedScanner")
        for unit in (module, "FixedBuffer.lean", "BufferKernel.lean", "LinkedKernel.lean",
                     "SequenceFrames.lean", "FrameLimit.lean", "WholeAppend.lean"):
            require((work / unit).read_bytes() == (native.ROOT / "lean" / unit).read_bytes(),
                    "changed buffered scanner proof")
        result = execute(module, cwd=work, limit=len(expected))
        require(path.read_bytes() == request and result == expected, "buffered decisions differ")
        rust = work / "buffered"
        rust.mkdir()
        frames = sequence_frames.sources(native.ROOT)
        require(replay.identity(frames) == scope["frames"], "changed frame subject")
        lines = harness.decode("ascii").splitlines()
        for name, (buffer, client) in builds.items():
            sources = {"batch.bin": data, "bounded.rs": frames["bounded.rs"], "fixed.rs": buffer, "input.rs": client,
                       "sequence.rs": files["sequence.rs"], "field.rs": files["field.rs"]}
            for key, raw in sources.items():
                (rust / key).write_bytes(raw)
            answer = outputs[name]
            debug, optimized = a1.rust_outputs(run, rust, lines, len(answer))
            require(debug == optimized == answer, f"wrong buffered result for {name}")
            require((rust / "__driver.rs").read_bytes() == "\n".join(lines).encode("ascii")
                    and all((rust / key).read_bytes() == raw for key, raw in sources.items()),
                    "changed buffered driver")
        require(current() == scope, "changed buffered scope")
        print("Buffered scanner " + json.dumps(scope, sort_keys=True), flush=True)
    from tools import whole_append
    whole_append.exercise(files, request, expected, builds, scope, work, stage, execute, run)


def current():
    files, _, subject = field_sequence.subject_inputs(native.ROOT)
    packet, decisions, _, _, links = linked_scanner.prepare(files, subject)
    return prepare(files, packet, decisions, links)[-1]


def validate(observed):
    expected = current()
    require(canonical(observed.get(PHASE)) == canonical(expected), "missing or stale buffered scan")
    for name, key, value in (("frames.stack", "subject", expected["frames"]),
                             (linked_scanner.PHASE, "subject", expected["links"]),
                             ("buffer.correspondence", "projection", expected["buffer"])):
        row = observed.get(name)
        require(type(row) is dict and row.get(key) == value, "detached buffered component")
