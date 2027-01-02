"""D6 first unfunded descent on the original sequence and slot corpus."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, field_sequence, native, replay, sequence_frames
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "frames.blocked"
APPROVED = "7df5115ea7cc3e56c8a3be190041ce1217e37da605960c3aac7f6c728fd2ab39"
EDITS = (
    (b"if live >= slots {", b"if live > slots {"),
    (b"offset: base,", b"offset: base + 2,"),
    (b"depth,\n                    required: live", b"depth: depth - 1,\n                    required: live"),
    (b"required: live + 1,", b"required: live,"),
)


def project(raw):
    """Recognize the full reviewed loop or exactly one changed operation."""
    if sha256(raw).hexdigest() == APPROVED:
        return [True] * len(EDITS)
    matches = [i for i, (good, bad) in enumerate(EDITS)
               if raw.count(bad) == 1 and sha256(raw.replace(bad, good)).hexdigest() == APPROVED]
    require(len(matches) == 1, "unsupported descent projection")
    return [i != matches[0] for i in range(len(EDITS))]


def encode(points, variant):
    stop, header, parent, child = variant
    # Delaying the guard admits exactly one extra slot. At the old
    # threshold both programs return the entire original report.
    result = bytearray()
    for level, required, offset in points[0 if stop else 1:]:
        result.extend((1, level if parent else level-1, required if child else required-1))
        result.extend((offset if header else offset+2).to_bytes(4, "little"))
    result.extend(bytes(1 if stop or not points else 2))
    return result


def prepare(inputs, data):
    raw = inputs["bounded.rs"]
    programs = [raw]
    for good, bad in EDITS:
        require(raw.count(good) == 1, "missing descent operation")
        programs.append(raw.replace(good, bad))
    variants = [project(program) for program in programs]
    require(variants == [[i != j for i in range(4)] for j in range(-1, 4)], "wrong descent variants")
    outputs = [bytearray() for _ in programs]
    cases = refused = inner = 0
    for depth, source in sequence_frames.cases():
        points = sequence_frames.traversal(depth, field_sequence.observe(depth, source))[3]
        cases += 1
        refused += len(points)
        inner += sum(offset > 0 for _, _, offset in points)
        for result, variant in zip(outputs, variants, strict=True):
            result.extend(encode(points, variant))
    transcripts = [bytes(out) for out in outputs]
    oracle = b"".join(bytes([all(v)]) + out for v, out in zip(variants, transcripts, strict=True))
    require((cases, refused, inner) == (16203, 3590, 1636) and len(set(transcripts)) == 5
            and len(oracle) == 194946 <= native.MAX_PACKET, "incomplete refusal controls")
    table = canonical(variants)
    files = {f"program/{i}": p for i, p in enumerate(programs)}
    files.update({name: (native.ROOT / name).read_bytes() for name in
                  ("lean/FrameLimit.lean", "lean/FrameLimitTests.lean", "tools/frame_limit.py")})
    details = dict(subject=replay.identity(dict(files, data=data, oracle=oracle, table=table)),
                   frames=replay.identity(inputs), cases=cases, refusals=refused, nonzero_offsets=inner,
                   variants=len(variants), bytes=len(oracle))
    return programs, table, transcripts, oracle, details


def validate(observed):
    frames = sequence_frames.sources(native.ROOT)
    expected = prepare(frames, sequence_frames.corpus()[0])[-1]
    require(canonical(observed.get(PHASE)) == canonical(expected) and
            observed.get("frames.stack", {}).get("subject") == expected["frames"], "detached descent evidence")


def exercise(work, stage, build, execute, run, inputs, data):
    with phase(PHASE) as details:
        programs, table, transcripts, oracle, scope = prepare(inputs, data)
        path = work / "guards.json"
        path.write_bytes(table)
        build("FrameLimit")
        module = stage("FrameLimitTests")
        require(execute(module, cwd=work, limit=len(oracle)) == oracle, "wrong descent model")
        require(path.read_bytes() == table and (work / "sequences.bin").read_bytes() == data
                and all((work / name).read_bytes() == (native.ROOT / "lean" / name).read_bytes()
                        for name in (module, "FrameLimit.lean", "SequenceFrames.lean")), "changed descent model")
        for program, answer in zip(programs, transcripts, strict=True):
            with TemporaryDirectory(dir=work) as directory:
                rust = Path(directory)
                files = {"bounded.rs": program, "field.rs": inputs["field.rs"], "sequences.bin": data}
                for name, value in files.items():
                    (rust / name).write_bytes(value)
                lines = inputs["refusals.rs"].decode("ascii").split("\n")
                slow, fast = a1.rust_outputs(run, rust, lines, len(answer))
                require(slow == answer == fast and (rust / "__driver.rs").read_bytes() == inputs["refusals.rs"]
                        and all((rust / name).read_bytes() == value for name, value in files.items()),
                        "wrong descent replay")
        require(inputs == sequence_frames.sources(native.ROOT) and scope == prepare(inputs, data)[-1],
                "changed descent inputs")
        details.update(scope)
