"""Peak live parent continuations on the existing nested sequence parser."""

from collections import Counter

from tools import a1, a4, evidence, field_sequence, native, replay
from tools.benchmark import phase
from tools.repository import require

MODEL = (*field_sequence.MODEL[:-1], "SequenceFrames", "SequenceFramesTests")
PHASES = ("frames.model", "frames.stack", "frames.controls")


def cases():
    yield from field_sequence.cases()
    frame = field_sequence.frame
    for level in (1, 2, 8, 64, 255):
        yield level, b""
        yield level, frame(b"") * 256
        for child in (b"", b"x", b"\xfe\xff", b"\x01\x00"):
            nested = child
            for _ in range(level):
                nested = frame(nested)
            yield level, nested + nested
            # The fault in the first child prevents reaching a deeper sibling.
            yield level, frame(b"x") + nested


def traversal(depth, report):
    """Sweep absolute payload ends. No recursive call-depth subtraction."""
    require(type(depth) is int and 0 <= depth <= 255 and type(report) is bytes and len(report) >= 6
            and (len(report)-6) % 8 == 0 and report[-6] in (0, 1, 2, 4), "bad frame report")
    ends, records = [], []
    peak = skipped = total = 0
    for i in range(0, len(report)-6, 8):
        tag, level = report[i:i+2]
        offset = int.from_bytes(report[i+2:i+6], "little")
        size = int.from_bytes(report[i+6:i+8], "little")
        while ends and ends[-1] <= offset:
            ends.pop()
        require(tag == 3 and level + len(ends) == depth, "bad parent sequence")
        if level:
            total += 1
            ends.append(offset + 2 + size)
            if len(ends) > peak:
                peak = len(ends)
                records.append((level, peak, offset))
            if size:
                skipped = max(skipped, len(ends))
    return peak, skipped, total, records


def pressure(depth, report):
    return traversal(depth, report)[:3]


def corpus():
    inputs, expected = bytearray(), bytearray()
    counts = Counter()
    for depth, data in cases():
        inputs.extend(bytes([depth]) + len(data).to_bytes(4, "big") + data)
        report = field_sequence.observe(depth, data)
        peak, skipped, total = pressure(depth, report)
        require(peak <= depth and 2*peak <= len(data), "invalid sequence peak")
        expected.extend(bytes([peak]) + report)
        counts["cases"] += 1
        counts["positive"] += peak > 0
        counts["maximum"] += peak == 255
        counts["error"] += report[-6] != 4
        counts["empty_skipped"] += skipped != peak
        counts["cumulative"] += total != peak
        counts["declared"] += depth != peak
    require(counts == dict(cases=16203, positive=1954, maximum=4, error=15874, empty_skipped=475,
                           cumulative=305, declared=11277), "incomplete frame comparisons")
    require(max(len(inputs), len(expected)) <= native.MAX_PACKET, "oversized frame corpus")
    return bytes(inputs), bytes(expected), dict(counts)


def sources(root):
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes() for name in MODEL}
    for path in (*field_sequence.DRIVERS, "tools/sequence_frames.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    parser = a4.read_crate(native.ROOT / "profiles/parser")
    require(set(parser) == {"field.rs", "sequence.rs", "corpus.rs", "repeated.rs"}, "changed parser inventory")
    inputs["field.rs"] = parser["field.rs"]
    files = a4.read_crate(native.ROOT / "profiles/frames")
    require(set(files) == {"bounded.rs", "replay.rs", "refusals.rs"}, "changed frame inventory")
    inputs.update(files)
    inputs["context"] = evidence.canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    return inputs


def measurement(inputs, data, expected, counts):
    return dict(subject=replay.identity(inputs), batch=replay.identity(dict(cases=data, expected=expected)),
                counts=counts)


def validate(observed):
    expected = evidence.canonical(measurement(sources(native.ROOT), *corpus()))
    require(all(evidence.canonical(observed.get(name)) == expected for name in PHASES),
            "incomplete frame measurements")


def exercise(compiler, root, work, run):
    work.mkdir()
    inputs = sources(root)
    data, expected, counts = corpus()
    details = measurement(inputs, data, expected, counts)
    path = work / "sequences.bin"
    path.write_bytes(data)
    with phase(PHASES[0], **details):
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        for name in MODEL[:-1]:
            build(name)
        actual = execute(stage(MODEL[-1]), cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == data, "frame model disagreement")
        require(all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"] for m in MODEL),
                "changed frame model")
    with phase(PHASES[1], **details):
        for name in ("field.rs", "bounded.rs"):
            (work / name).write_bytes(inputs[name])
        lines = inputs["replay.rs"].decode("ascii").split("\n")
        slow, fast = a1.rust_outputs(run, work, lines, len(expected))
        require(slow == fast == expected, "bounded stack disagreement")
    with phase(PHASES[2], **details):
        binary = work / "frame-tests"
        run("rustc", "--edition=2024", "--target", native.HOST, "--test", work / "__driver.rs",
            "-o", binary, cwd=work)
        run(binary, cwd=work)
        require((work / "__driver.rs").read_bytes() == inputs["replay.rs"]
                and all((work / p).read_bytes() == inputs[p] for p in ("field.rs", "bounded.rs"))
                and path.read_bytes() == data and inputs == sources(native.ROOT), "changed frame inputs")
    from tools import frame_limit
    frame_limit.exercise(work, stage, build, execute, run, inputs, data)
    print(f"Checked {counts['cases']} frame peaks and {counts['positive']} one-short refusals.", flush=True)
