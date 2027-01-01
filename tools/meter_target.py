"""E2. Replay the E1 state machine over actual checked F6 arithmetic transcripts."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from tools import a1, f5, f6, f6_use, meter, native, object_relocation, release_coverage, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "e2.meter"
CHECK = b'"E2/meter"'
REJECT = "E2 composition: kernel rejected proof"
EXTRA = ("Meter", "MeterTarget")
DRIVERS = ("tools/meter_target.py", "tools/meter.py", "rust-toolchain.toml")
ENTRIES = ("add", "sub")


def adapt(entry, lanes):
    """An unavailable leaf cannot be converted into a successful saturated reply."""
    require(type(entry) is str and entry in ENTRIES, "unknown meter operation")
    if lanes is None:
        return None
    require(type(lanes) is tuple and len(lanes) == 3 and
            all(type(n) is int and 0 <= n < 256 for n in lanes), "invalid meter return")
    low, status, saved = lanes
    require(saved == 37, "meter caller clobbered")
    require(status == 0 or status == (1 if entry == "add" else 2), "unexpected meter fault")
    if status:
        return 255 if entry == "add" else 0
    return low


def trace(data, invoke):
    """Process each complete frame exactly once. Withhold the trace on unavailable arithmetic."""
    require(type(data) is bytes and len(data) <= native.MAX_PACKET and not len(data) % 2, "bad meter frames")
    state, output = 0, bytearray()
    for i in range(0, len(data), 2):
        tag, amount = data[i:i+2]
        ok = True
        if tag in (1, 2):
            entry = ENTRIES[tag-1]
            state = adapt(entry, invoke(entry, state, amount))
            if state is None:
                return None
        elif tag == 0 and not amount:
            state = 0
        elif (tag, amount) != (3, 0):
            ok = False
        output.extend((ok, state))
    return bytes(output)


def compare(data, expected, stream):
    """Index the existing Lean F6Corpus output, retaining status and saved byte."""
    require(type(stream) is bytes and len(stream) == 3 * f6.PAIRS, "incomplete meter native stream")
    coverage = {name: bytearray(a1.PAIRS) for name in ENTRIES}
    faults = dict.fromkeys(ENTRIES, 0)

    def invoke(entry, x, y):
        pair = 256*x + y
        start = 3 * (a1.PAIRS*f6.ENTRIES.index(entry) + pair)
        lanes = tuple(stream[start:start+3])
        if not coverage[entry][pair]:
            faults[entry] += lanes[1] != 0
            coverage[entry][pair] = 1
        return lanes

    require(trace(data, invoke) == expected, "native meter reply mismatch")
    require(all(all(coverage[k]) and faults[k] == 32640 for k in ENTRIES), "missing meter pairs or faults")


def withdrawal(images, checker, inventory):
    """Two arithmetic faults, then reset. The final state alone misses either residue error."""
    args = dict(checker=checker, inventory=inventory)
    data = bytes((1, 255, 1, 1, 0, 0, 2, 1, 0, 0))
    expected = meter.simulate(data)
    require(expected == bytes((1, 255, 1, 255, 1, 0, 1, 0, 1, 0)), "meter saturation witness changed")
    for failure in (None, 0, 1, 2):
        visits = []

        def invoke(entry, x, y):
            request = f6_use.Request(entry, 0x4000, x, y)
            scope, _, _ = f6_use.review(request, **args)
            linked = object_relocation.link(f6_use.objects(entry, images[entry]), entry=entry, load_base=request.base)
            old = f6_use.Observation(scope, 1, 0, 0, 2, 32)
            current = replace(old, now=2 if len(visits) == failure else 1)
            visits.append((entry, x, y))
            return f6_use.simulate(request, request, old, current, linked, **args)

        result = trace(data, invoke)
        calls = [("add", 0, 255), ("add", 255, 1), ("sub", 0, 1)]
        require(result == (expected if failure is None else None) and
                visits == (calls if failure is None else calls[:failure+1]), "meter ignored expiry")


def inputs(root):
    files = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes()
             for name in (*EXTRA, "MeterTargetReplay")}
    files.update({p: (native.ROOT / p).read_bytes() for p in (*meter.RUST, *meter.FUNCTIONS, *DRIVERS)})
    return files


def measurement(root):
    files = inputs(root)
    program = {p: files[p] for p in (*meter.RUST, *meter.FUNCTIONS)}
    data = bytes(v for frame in meter.frames() for v in frame)
    expected = meter.simulate(data)
    source = dict(frames=len(data)//2, program=replay.identity(program), device=meter.device_id(program),
                  input=sha256(data).hexdigest(), expected=sha256(expected).hexdigest())
    parents = {name: f5.encode(f6.leaf(name)) for name in f6.ENTRIES}
    images = {name: f6.lower(f6.leaf(name)) for name in f6.ENTRIES}
    target = dict(abi=f6.ABI, parents=replay.identity(parents), images=replay.identity(images),
                  checker=replay.identity(f6.checker_inputs(root)))
    scope = dict(subject=replay.identity(dict(files, source=canonical(source), target=canonical(target),
                                              request=CHECK, host=canonical(native.HOST))),
                 inventory=release_coverage.inventory()[0], pairs=2*a1.PAIRS, faults=2*32640, **source, **target)
    return files, data, expected, source, target, scope


def validate(observed):
    _, _, _, source, target, scope = measurement(native.ROOT)
    require(canonical(observed.get(PHASE)) == canonical(scope) and
            canonical(observed.get("e1.rust")) == canonical(source), "stale E2 source or replay")
    for phase_name in f6.PHASES:
        row = observed.get(phase_name)
        require(type(row) is dict and all(row.get(key) == value for key, value in target.items()),
                "stale E2 arithmetic target")


def exercise(root, work, stage, build, isolated, parents, images, stream):
    files, data, expected, _, target, scope = measurement(root)
    require(target["images"] == replay.identity(images) and target["parents"] == replay.identity(parents),
            "E2 target drift")
    with phase(PHASE, **scope):
        for name in EXTRA:
            build(name)
        worker = stage("MeterTargetReplay")
        sources = {Path(key).name: files[key] for key in (meter.DEVICE, *meter.FUNCTIONS)}
        for key, raw in sources.items():
            (work / key).write_bytes(raw)
        originals = sources | {name + ".f5": parents[name] for name in ENTRIES}
        originals.update({name + ".x64": images[name] for name in ENTRIES})

        def check_files():
            require(all((work / key).read_bytes() == raw for key, raw in originals.items()), "E2 input drift")

        check_files()
        row = a1.replay_packet(work, isolated, worker, CHECK)
        require(type(row) is dict and set(row) == {"root", "axioms"} and row["root"] == "Replay.meterTarget"
                and replay.allowed_axioms(row["axioms"]), "bad E2 root")
        compare(data, expected, stream)
        withdrawal(images, target["checker"], scope["inventory"])
        # A stale theorem must fail at the exact submitted source, parent or image.
        swapped = sources["device.rs"].replace(b"credit(self.0", b"remaining(self.0")
        for key, edited in (("device.rs", swapped), ("credit.rs", sources["remaining.rs"]),
                            ("remaining.rs", sources["credit.rs"]), ("add.f5", parents["sub"]),
                            ("sub.f5", parents["add"]), ("add.x64", images["wrap"]),
                            ("sub.x64", f6.clobber(images["sub"]))):
            require(originals[key] != edited, "ineffective E2 mutation")
            (work / key).write_bytes(edited)
            a1.replay_packet(work, isolated, worker, CHECK, REJECT)
            (work / key).write_bytes(originals[key])
            check_files()
        require(inputs(native.ROOT) == files and release_coverage.inventory()[0] == scope["inventory"],
                "E2 checkout drift")
