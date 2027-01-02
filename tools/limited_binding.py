"""A14 checked packets with D6 continuation budgets. Offline comparisons."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, field_sequence, frame_limit, native, replay, sequence_frames
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.limited"
APPROVED = "8741ce65ed797175506647c54b1f35fb57786cf0258e4c8610c706b9aebab82f"
EDITS = {
    "extra": (b"depth, slots) {", b"depth, slots.saturating_add(1)) {"),
    "hidden": (b"Err(blocked) => return Err(blocked)", b"Err(_) => return Ok(None)"),
    "header": (b"offset.checked_add(2)?", b"offset.checked_add(0)?"),
}


def project(code):
    if sha256(code).hexdigest() == APPROVED:
        return "strict"
    found = [key for key, (original, changed) in EDITS.items()
             if code.count(changed) == 1 and sha256(code.replace(changed, original)).hexdigest() == APPROVED]
    require(len(found) == 1, "unsupported bounded receiver")
    return found[0]


def variants(source):
    require(project(source) == "strict", "unapproved bounded receiver")
    result = {"strict": source}
    for key, (before, after) in EDITS.items():
        require(source.count(before) == 1, "missing bounded operation")
        result[key] = source.replace(before, after)
        require(project(result[key]) == key, "ineffective bounded operation")
    return result


def borrow(source, fields, header):
    result = bytearray()
    for _, offset, size in fields:
        start = offset if header else offset + 2
        data = source[start:start+size]
        require(len(data) == size, "payload outside current bytes")
        result.append(not header)
        result.extend(field_sequence.frame(data))
    return bytes(result)


def verdict(blocks, slots, valid, program):
    """Report one blocked header, mismatch, or accepted record before its views."""
    index = slots + (program == "extra")
    if index < len(blocks):
        if program == "hidden":
            return bytes(1)
        level, need, offset = blocks[index]
        return bytes((2, level, need)) + offset.to_bytes(4, "little")
    return bytes([valid])


def corpus(probes):
    packed, peaks, lean = bytearray(), bytearray(), bytearray()
    outputs = {key: bytearray() for key in ("strict", *EDITS)}
    counts = Counter()
    for depth, source in field_sequence.cases():
        fields, _ = field_sequence.logical(depth, source)
        packet = field_sequence.observe(depth, source)
        peak, _, _, blocks = sequence_frames.traversal(depth, packet)
        peaks.append(peak)
        group = list(probes(packet))
        packed.append(len(group))
        right = borrow(source, fields, False)
        shifted = borrow(source, fields, True)
        counts["cases"] += 1
        counts["views"] += len(fields)
        counts["earlier_valid"] += peak > 0
        counts["fault_at_peak"] += peak > 0 and packet[-6] != 4
        counts["header_changes"] += right != shifted
        for raw, clause in group:
            packed.extend(field_sequence.frame(raw))
            valid = clause == "valid"
            for slots in range(peak + 1):
                counts["attempts"] += 1
                counts["blocked"] += slots < peak
                counts["blocked_forgery"] += slots < peak and not valid
                counts["invalid"] += slots == peak and not valid
                for name, result in outputs.items():
                    event = verdict(blocks, slots, valid, name)
                    if name == "strict":
                        lean.extend(event)
                    result.extend(event)
                    if event == b"\x01":
                        result.extend(shifted if name == "header" else right)
    require(counts == dict(cases=16153, views=4313, earlier_valid=1909, fault_at_peak=1642,
                           header_changes=2372, attempts=91446, blocked=17660, blocked_forgery=15415,
                           invalid=57633), "changed bounded receiver coverage")
    streams = {key: bytes(value) for key, value in outputs.items()}
    require(len(set(streams.values())) == 4 and
            max(map(len, (packed, peaks, lean, *streams.values()))) <= native.MAX_PACKET,
            "incomplete bounded receiver controls")
    return bytes(packed), bytes(peaks), bytes(lean), streams, dict(counts)


def prepare(crate, sources, probes):
    frames = sequence_frames.sources(native.ROOT)
    require(frames["field.rs"] == sources["field.rs"] and all(frame_limit.project(frames["bounded.rs"])),
            "detached bounded decoder")
    programs = variants(crate["limited.rs"])
    packet, peaks, lean, outputs, counts = corpus(probes)
    require(packet == sources["bindings.bin"], "changed bounded packet input")
    units = {path: (native.ROOT / path).read_bytes() for path in
             ("lean/FrameLimit.lean", "lean/SequenceFrames.lean", "tools/limited_binding.py",
              "tools/frame_limit.py")}
    units.update({"bounded.rs": frames["bounded.rs"], "binding.rs": crate["binding.rs"],
                  "peaks.bin": peaks, "within.rs": crate["within.rs"], "decisions": lean})
    for key, program in programs.items():
        units["limited/" + key] = program
        units["output/" + key] = outputs[key]
    scope = dict(frames=replay.identity(frames), projection=replay.identity(units | sources), **counts)
    return units, scope


def validate(observed):
    # The payload validator reconstructs the projection, outcomes and counts.
    # Require the Rust campaign on that subject and both D6 checks as well.
    payloads = observed.get("sequence.payloads")
    require(type(payloads) is dict and type(payloads.get("limited")) is dict and "projection" in payloads
            and type(observed.get("frames.stack")) is dict and type(observed.get(frame_limit.PHASE)) is dict,
            "missing bounded payload scope")
    scope = payloads["limited"]
    frames = replay.identity(sequence_frames.sources(native.ROOT))
    require(scope.get("frames") == frames and observed["frames.stack"].get("subject") == frames
            and observed[frame_limit.PHASE].get("frames") == frames
            and canonical(observed.get(PHASE)) == canonical(dict(scope, binding=payloads["projection"])),
            "detached bounded payload observations")


def exercise(scope, units, sources, work, run):
    with phase(PHASE, binding=scope["projection"], **scope["limited"]):
        for key in ("strict", *EDITS):
            with TemporaryDirectory(dir=work) as directory:
                rust = Path(directory)
                files = sources | {k: units[k] for k in ("bounded.rs", "binding.rs", "peaks.bin")}
                files["limited.rs"] = units["limited/" + key]
                for name, value in files.items():
                    (rust / name).write_bytes(value)
                files["__driver.rs"] = units["within.rs"]
                lines = units["within.rs"].decode("ascii").split("\n")
                answer = units["output/" + key]
                debug, optimized = a1.rust_outputs(run, rust, lines, len(answer))
                require(debug == optimized == answer, f"bounded payload disagreement for {key}")
                if key == "strict":
                    run("rustc", "--edition=2024", "--target", native.HOST, "--test", rust / "__driver.rs",
                        "-o", rust / "tests", cwd=rust)
                    run(rust / "tests", cwd=rust)
                require(all((rust / name).read_bytes() == value for name, value in files.items()),
                        "changed bounded payload inputs")
