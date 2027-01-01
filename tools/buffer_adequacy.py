"""X5. Keep each full-buffer rejection fixed while varying one obligation."""

from hashlib import sha256
import json

from tools import fixed_buffer as fixture, native, replay, spec_mutations
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "spec.buffer"
TOTAL = fixture.COUNTS["rejected"]


def variants(source):
    _, overwrite = fixture.controls(source)
    controls = {"original": source, "overwrite": overwrite}
    for key, raw in (("zero", source), ("both", overwrite)):
        require(raw.count(b"return Err(value);") == 1, "review rejected byte site")
        controls[key] = raw.replace(b"return Err(value);", b"return Err(0);")
    require(len(set(controls.values())) == 4, "duplicate buffer intervention")
    return controls


def read(raw):
    """Read the actual prefix immediately before each attempted store."""
    require(type(raw) is bytes and len(raw) <= native.MAX_PACKET, "invalid mutation transcript")
    pos = 0

    def take(n):
        nonlocal pos
        require(pos + n <= len(raw), "short mutation transcript")
        pos += n
        return raw[pos - n:pos]

    def record(size):
        require(int.from_bytes(take(2), "little") == size, "unexpected buffer length")
        prefix = take(size)
        require(take(2) == (b"\x01" + prefix[-1:] if prefix else bytes(2))
                and take(6) == bytes(6), "inconsistent prefix probes")
        return prefix

    rejected = {}
    for case, (capacity, data) in enumerate(fixture.cases()):
        state = record(0)
        for step, byte in enumerate(data):
            ok, value = take(2)
            before = state
            state = record(min(step + 1, capacity))
            if step < capacity:
                require((ok, value) == (1, 0) and state == before + bytes([byte]), "unexpected successful push")
            else:
                require(ok == 0, "missing rejection")
                key = (case, capacity, step)
                rejected[key] = dict(prior=list(before), after=list(state), offered=byte, returned=value)
    require(pos == len(raw) and len(rejected) == TOTAL, "incomplete rejection inventory")
    return rejected


def zeroed(raw):
    """Predict only the return-byte edit, preserving the other implementation's stores."""
    result = bytearray(raw)
    pos = 0
    for capacity, data in fixture.cases():
        pos += 10
        for step in range(len(data)):
            if step >= capacity:
                require(pos + 1 < len(raw) and raw[pos:pos+2] == bytes((0, data[step])), "wrong return site")
                result[pos+1] = 0
            pos += 12 + min(step + 1, capacity)
    require(pos == len(raw), "wrong return framing")
    return bytes(result)


def compare(records):
    # The required prior prefix is local to this implementation and step.
    # A previous rejected write may already have changed it.
    def trial(rule):
        domain = ((key, (bytes(r["prior"]).hex(), r["offered"])) for key, r in records.items())

        def actual(key):
            row = records[key]
            return bytes(row["after"]).hex(), row["returned"]

        return spec_mutations.trial(domain, actual, rule, total=TOTAL)

    exact = trial(lambda want, got: want == got)
    state = trial(lambda want, got: want[0] == got[0])
    value = trial(lambda want, got: want[1] == got[1])
    restored = trial(lambda want, got: want[0] == got[0] and want[1] == got[1])
    require(exact == restored, "restoring rejection guarantees changed the evidence")
    return dict(exact=exact, preserve_only=state, return_only=value, restored=restored)


def prepare(subject, controls, outputs):
    require(tuple(controls) == tuple(outputs) == ("original", "overwrite", "zero", "both"),
            "missing buffer intervention")
    trials, verdicts, rows = [], [], {}
    for name, raw in outputs.items():
        records = read(raw)
        rows[name] = compare(records)
        for r in records.values():
            trials.append(r)
            verdicts.append([r["prior"] == r["after"], r["offered"] == r["returned"]])
    for name, counts in (("original", (0, 0, 0)), ("overwrite", (1543, 1543, 0)),
                         ("zero", (2047, 0, 2047)), ("both", (2053, 1543, 2047))):
        require(tuple(rows[name][key]["failures"] for key in ("exact", "preserve_only", "return_only")) == counts,
                "changed rejection sensitivity")
    packet, expected = canonical(trials), canonical(verdicts)
    require(max(len(packet), len(expected)) <= native.MAX_PACKET, "oversized rejection packet")
    sources = {path: (native.ROOT / path).read_bytes() for path in
               ("tools/buffer_adequacy.py", "lean/BufferAdequacy.lean", "tools/spec_mutations.py")}
    sources.update(subject=canonical(subject), packet=packet, expected=expected)
    for name, source in controls.items():
        sources[name + ".rs"] = source
        sources[name + ".bin"] = outputs[name]
    return packet, expected, dict(buffer=subject, subject=replay.identity(sources), results=rows)


def exercise(source, subject, original, transcripts, check, work, stage, execute):
    with phase(PHASE) as details:
        controls = variants(source)
        overwrite = transcripts[controls["overwrite"]]
        outputs = dict(original=original, overwrite=overwrite)
        for name, base in (("zero", original), ("both", overwrite)):
            outputs[name] = check(controls[name], zeroed(base))
        packet, expected, scope = prepare(subject, controls, outputs)
        details.update(scope)
        path = work / "rejections.json"
        path.write_bytes(packet)
        proof = stage("BufferAdequacy")
        actual = execute(proof, cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == packet, "rejection contract disagreement")
        require((work / proof).read_bytes() == (native.ROOT / "lean" / proof).read_bytes(),
                "changed rejection proof")
        print("Rejection guarantees " + json.dumps(scope["results"], sort_keys=True), flush=True)


def validate(observed):
    files = fixture.fixture_sources(fixture.FIXTURE, ())
    inputs = fixture.fixture_inputs(fixture.FIXTURE, native.ROOT)
    subject = fixture.subject(inputs, files)
    data, original, _, overwrite, counts = fixture.corpus()
    scope = dict(subject=subject, corpus=sha256(data).hexdigest(), expected=sha256(original).hexdigest(), **counts)
    require(all(observed.get(name) == scope for name in fixture.FIXTURE.phases()), "unbound buffer measurements")
    outputs = dict(original=original, overwrite=overwrite, zero=zeroed(original), both=zeroed(overwrite))
    details = prepare(subject, variants(files["fixed.rs"]), outputs)[-1]
    require(canonical(observed.get(PHASE)) == canonical(details), "stale rejection comparison")
