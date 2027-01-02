"""A13. Check the first field's demand at every visible input boundary."""

from hashlib import sha256
import json

from tools import a1, a4, length_field, native, replay, slice_source
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "parser.demand"
APPROVED = "68f5abe7ec5b6644956a4755b8517dc062fa45ca4ed29d9fd190a5b9b7866938"
ARMS = {
    "header": (b"Demand::More(2 - input.len())", b"Demand::More(2)"),
    "overflow": (b"Demand::Reject", b"Demand::More(1)"),
    "body": (b"Demand::More(count - (input.len() - 2))", b"Demand::More(count)"),
    "success": (b"Demand::Ready(field)", b"Demand::More(0)"),
}


def project(raw):
    """Match the entire file, with just one independently changed arm at a time."""
    require(type(raw) is bytes and 0 < len(raw) <= a4.MAX_CRATE, "bad field demand source")
    if sha256(raw).hexdigest() == APPROVED:
        return dict.fromkeys(ARMS, True)
    matches = []
    for arm, (good, bad) in ARMS.items():
        if raw.count(bad) == 1 and sha256(raw.replace(bad, good)).hexdigest() == APPROVED:
            matches.append(arm)
    require(len(matches) == 1, "unsupported field demand caller")
    return {key: key != matches[0] for key in ARMS}


def variants(source):
    require(all(project(source).values()), "unapproved field demand baseline")
    yield source
    for name, (old, new) in ARMS.items():
        require(source.count(old) == 1, "ambiguous demand control")
        changed = source.replace(old, new)
        require(not project(changed)[name], "ineffective demand control")
        yield changed


def signal(size, stop, change=None):
    """Independent end-position specification. The header is hidden below two bytes."""
    if size < 2:
        return 0, 2 if change == "header" else 2 - size
    if stop > 65535:
        return (0, 1) if change == "overflow" else (1, 0)
    if size < stop:
        return 0, stop - (2 if change == "body" else size)
    return (0, 0) if change == "success" else (2, stop)


def receive(size, stop, change, expected):
    """Both requested boundaries must be minimal and make bounded progress."""
    if expected == (0, 0):
        return False
    for seen in (0, 1, 2, size-1):
        seen = max(0, min(seen, size))
        for _ in range(3):
            current = signal(seen, stop, change)
            if current[0] or seen == size:
                if current != expected:
                    return False
                break
            target = seen + current[1]
            if not seen < target <= 65535:
                return False
            if target <= size and signal(target-1, stop, change) != (0, 1):
                return False
            seen = min(target, size)
        else:
            return False
    return True


def corpus():
    changes = [None, *ARMS]
    streams = {key: bytearray() for key in changes}
    counts = dict.fromkeys(ARMS, 0)
    failures = dict.fromkeys(ARMS, 0)
    lean = bytearray()
    for data in length_field.cases():
        size = len(data)
        stop = 2 + int.from_bytes(data[:2], "little")
        reference = signal(size, stop)
        for key in changes:
            tag, n = answer = signal(size, stop, key)
            direct = bytes((tag,)) + n.to_bytes(2, "little")
            valid = receive(size, stop, key, answer)
            if key is None:
                require(valid, "approved field demand lost progress")
            else:
                counts[key] += reference != answer
                failures[key] += not valid
            streams[key].append(valid)
            streams[key].extend(direct)
            lean.extend(direct)
    require(len(lean) == 15 * length_field.CASE_COUNT and len(lean) <= native.MAX_PACKET
            and all(counts.values()) and all(failures.values()), "incomplete demand controls")
    return bytes(lean), list(map(bytes, streams.values())), counts, failures


def materials():
    rust = a4.read_crate(native.ROOT / "profiles/demand")
    require(rust.keys() == {"demand.rs", "receive.rs"}, "changed field demand inventory")
    for path in ("lean/FieldDemand.lean", "lean/FieldDemandTests.lean", "tools/field_demand.py",
                 "tools/a4.py"):
        rust[path] = (native.ROOT / path).read_bytes()
    return rust


def prepare():
    parser = length_field.input_files(native.ROOT)
    subject = replay.identity(parser)
    source = parser[length_field.RUST[0]]
    data, answer, _, _ = length_field.corpus()
    scope = dict(subject=subject, corpus=sha256(data).hexdigest(), expected=sha256(answer).hexdigest(),
                 cases=length_field.CASE_COUNT)
    _, providers, accepted, details = slice_source.prepare(source, subject)
    inputs = materials()
    codes = list(variants(inputs["demand.rs"]))
    layouts = canonical([project(code) for code in codes])
    matrix = bytes(ok and index == 0 for ok in json.loads(accepted) for index in range(len(codes)))
    lean, streams, counts, failures = corpus()
    expected = matrix + lean
    require(len(expected) <= native.MAX_PACKET, "oversized field demand output")
    inputs.update({"fields.bin": data, "slice.json": providers, "demand.json": layouts, "field.rs": source})
    binding = {str(i): data for i, data in enumerate([*codes, *streams, expected])}
    info = dict(subject=replay.identity(inputs), results=replay.identity(binding), parser=scope,
                projection=details, combinations=len(matrix), approved=sum(matrix),
                changed=counts, failed_retries=failures)
    return info, inputs, codes, expected, streams


def exercise(work, stage, build, execute, run):
    info, inputs, codes, expected, streams = prepare()
    with phase(PHASE, **info):
        (work / "demand.json").write_bytes(inputs["demand.json"])

        def check():
            for name in ("fields.bin", "slice.json", "demand.json", "FieldDemand.lean", "FieldDemandTests.lean"):
                require((work / name).read_bytes() == inputs.get(name, inputs.get("lean/" + name)),
                        "changed field demand input")

        build("FieldDemand")
        module = stage("FieldDemandTests")
        check()
        require(execute(module, cwd=work, limit=len(expected)) == expected, "Lean field demand changed")
        rust = work / "demand"
        rust.mkdir()
        for name in ("field.rs", "fields.bin"):
            (rust / name).write_bytes(inputs[name])
        for code, output in zip(codes, streams, strict=True):
            (rust / "demand.rs").write_bytes(code)
            lines = inputs["receive.rs"].decode("ascii").split("\n")
            slow, fast = a1.rust_outputs(run, rust, lines, len(output))
            require(slow == fast == output, "Rust field demand changed")
            for name, content in {"field.rs": inputs["field.rs"], "fields.bin": inputs["fields.bin"],
                                  "demand.rs": code, "__driver.rs": inputs["receive.rs"]}.items():
                require((rust / name).read_bytes() == content, "changed field demand fixture")
        check()
        require(all(inputs[k] == v for k, v in materials().items()), "changed field demand source")


def validate(observed):
    expected = prepare()[0]
    require(canonical(observed.get(PHASE)) == canonical(expected)
            and canonical(observed.get("parser.correspondence")) == canonical(expected["projection"])
            and all(canonical(observed.get(name)) == canonical(expected["parser"])
                    for name in ("parser.model", "parser.rust", "parser.controls")),
            "detached field demand evidence")
