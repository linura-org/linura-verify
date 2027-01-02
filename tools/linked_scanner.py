"""Replay the consumer-owned field decoder and scanner contracts as one link."""

import json

from tools import a1, field_sequence, length_field, native, replay, sequence_program, slice_source
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "sequence.linked"


def witnesses(providers, callers):
    """Distinguish a bad decoder from a scanner that loses the child error position."""
    frame = field_sequence.frame
    valid = frame(frame(b"x")) + frame(b"")
    broken = frame(frame(b"") + b"\x01")
    data = b"".join(b"\x01" + len(s).to_bytes(4, "big") + s for s in (valid, broken))
    good = b"".join(field_sequence.observe(1, s) for s in (valid, broken))
    reset = b"".join(field_sequence.observe(1, s, reset=True) for s in (valid, broken))
    # With byte order reversed both outer headers request 768 bytes.
    wrong = bytes((2, 1, 0, 0, 0, 0)) * 2
    require(len({good, wrong, reset}) == 3, "ineffective link witnesses")
    require(b"from_be_bytes(*header)" in providers[4] and b"depth != 0" in callers[1],
            "review linked witness sites")
    return data, ((providers[2], callers[1], good),
                  (providers[4], callers[1], wrong), (providers[2], callers[3], reset))


def prepare(files, subject):
    inputs = length_field.input_files(native.ROOT)
    require(files["field.rs"] == inputs[length_field.RUST[0]], "different field provider")
    providers, left, decisions, field = slice_source.prepare(files["field.rs"], replay.identity(inputs))
    callers, right, answers, scan = sequence_program.prepare(files["sequence.rs"], subject)
    packet = canonical(dict(providers=json.loads(left), callers=json.loads(right)))
    matrix = [[p and c for c in json.loads(answers)] for p in json.loads(decisions)]
    require(len(matrix) == len(providers) == 12 and len(callers) == 15
            and all(len(row) == len(callers) for row in matrix)
            and matrix[0][0] and sum(map(sum, matrix)) == 9, "incomplete link matrix")
    expected = canonical(matrix)
    require(len(packet) <= native.MAX_PACKET, "oversized link packet")
    data, cases = witnesses(providers, callers)
    bindings = {path: (native.ROOT / path).read_bytes() for path in
                ("lean/LinkedKernel.lean", "lean/LinkedScanner.lean", "tools/linked_scanner.py")}
    bindings.update(packet=packet, matrix=expected, cases=data, field=canonical(field), scan=canonical(scan))
    for i, (provider, caller, answer) in enumerate(cases):
        bindings.update({f"{i}/field": provider, f"{i}/sequence": caller, f"{i}/answer": answer})
    details = dict(subject=replay.identity(bindings), provider=field["projection"], caller=scan["projection"],
                   links=len(providers) * len(callers), passed=sum(map(sum, matrix)), witnesses=len(cases))
    return packet, expected, data, cases, details


def exercise(files, subject, work, stage, build, execute, run, env):
    packet, expected, data, cases, details = prepare(files, subject)
    with phase(PHASE, **details):
        # The sequence task already compiled SequenceKernel. Its sibling parser
        # task runs independently, so compile the decoder in this private directory.
        build("SliceKernel")
        build("LinkedKernel")
        path = work / "links.json"
        path.write_bytes(packet)
        module = stage("LinkedScanner")
        for unit in (module, "LinkedKernel.lean", "SequenceKernel.lean", "SliceKernel.lean"):
            require((work / unit).read_bytes() == (native.ROOT / "lean" / unit).read_bytes(),
                    "changed linked scanner proof")
        result = execute(module, cwd=work, limit=len(expected))
        require(result == expected and path.read_bytes() == packet, "linked scanner matrix mismatch")
        rust = work / "linked"
        rust.mkdir()
        driver = files["repeated.rs"].decode("ascii").splitlines()
        for provider, caller, answer in cases:
            sources = {"field.rs": provider, "sequence.rs": caller, "sequences.bin": data}
            for name, raw in sources.items():
                (rust / name).write_bytes(raw)
            debug, optimized = a1.rust_outputs(run, rust, driver, len(answer))
            require(debug == optimized == answer, "linked Rust transcript mismatch")
            require(all((rust / name).read_bytes() == raw for name, raw in sources.items())
                    and (rust / "__driver.rs").read_bytes() == "\n".join(driver).encode("ascii"),
                    "changed linked Rust witness")
        require(prepare(files, subject)[-1] == details, "changed link inputs")
    print("Linked scanner checked 180 projection pairs and three Rust witnesses.", flush=True)
    from tools import buffered_scanner
    buffered_scanner.exercise(files, packet, expected, details, work, stage, build, execute, run)
    from tools import ingest
    ingest.exercise(files, packet, expected, details, work, stage, execute, run, env)


def validate(observed):
    files, _, subject = field_sequence.subject_inputs(native.ROOT)
    expected = prepare(files, subject)[-1]
    require(canonical(observed.get(PHASE)) == canonical(expected), "stale or absent linked scanner")
    for key, name in (("provider", "parser.correspondence"), ("caller", "sequence.correspondence")):
        row = observed.get(name)
        require(type(row) is dict and row.get("projection") == expected[key], "unbound linked component")
