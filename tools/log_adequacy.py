"""X5. Compare complete interrupted recovery with the six E5 endpoints."""

from hashlib import sha256
import json

from tools import a1, a4, native, prefix_log, replay, spec_mutations
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "spec.recovery"
TOTAL = 1302
# Expected distinguishing schedules, not counts of failed steps within a schedule.
# Each intervention changes the implementation while retaining the same inputs.
COUNTS = {
    # (all events, endpoints, durable only, visible only, hidden by endpoints)
    "original": (0, 0, 0, 0, 0),
    "expose": (312, 81, 0, 312, 231),
    "skip": (468, 246, 468, 0, 222),
    "both": (504, 282, 468, 366, 222),
}


def variants(source):
    view = b"        self.snapshot()"
    trim = b"        let remove = fuel.min"
    require(source.count(view) == source.count(trim) == 1, "review recovery mutation sites")
    leak = b"        if fuel == 0 { (&self.data, &self.data) } else { self.snapshot() }"
    omit = b"        let capacity = if fuel == 1 { 0 } else { fuel };\n        let remove = capacity.min"
    exposed = source.replace(view, leak)
    return dict(original=source, expose=exposed, skip=source.replace(trim, omit),
                both=exposed.replace(trim, omit))


def encode(case):
    def block(values):
        require(len(values) < 256 and all(type(v) is int and 0 <= v < 256 for v in values),
                "invalid recovery bytes")
        return bytes([len(values), *values])

    # The same validation used by E5 excludes torn publication and invalid cuts.
    prefix_log.trace(case)
    return (block(case["old"]) + block(case["batch"]) +
            bytes([case["staged"], case["published"]]) + block(case["steps"]))


def trace(case, *, expose=False, skip=False):
    """Use cumulative work from the original durable image, independent of Rust's truncation."""
    stored = case["old"] + case["batch"][:case["staged"]]
    committed = stored if case["published"] else case["old"]
    frames = [stored, committed]
    spent = 0
    for fuel in case["steps"]:
        if not (skip and fuel == 1):
            spent += fuel
        durable = stored[:max(len(committed), len(stored) - spent)]
        frames.extend((durable, durable if expose and fuel == 0 else committed))
    return frames + [committed, committed]


def endpoints(frames):
    # With no attempts the initial pair is also the last interrupted pair.
    return frames[:2] + frames[-4:]


def compare(want, got, trials, counts):
    require(len(want) == len(got) == len(trials) == TOTAL
            and all(len(a) == len(b) == 4 + 2 * len(t["steps"])
                    for a, b, t in zip(want, got, trials, strict=True)), "incomplete recovery trace")

    def trial(rule):
        return spec_mutations.trial(enumerate(want), got.__getitem__, rule, total=TOTAL)

    result = dict(
        complete=trial(lambda a, b: a == b),
        endpoints=trial(lambda a, b: endpoints(a) == endpoints(b)),
        durable=trial(lambda a, b: a[:-2:2] + a[-2:] == b[:-2:2] + b[-2:]),
        visible=trial(lambda a, b: a[1:-2:2] == b[1:-2:2]),
        hidden=trial(lambda a, b: a == b or endpoints(a) != endpoints(b)))
    require(tuple(row["failures"] for row in result.values()) == counts,
            "changed recovery sensitivity")
    for row in result.values():
        if row["first"]:
            row["first"]["schedule"] = trials[row["first"]["input"]]
    return result


def sources():
    files = a4.read_crate(native.ROOT / "profiles/recovery")
    require(files.keys() == {"corpus.rs", "log.rs"}, "changed recovery profile")
    paths = ("tools/log_adequacy.py", "lean/RecoveryTrace.lean", "tools/spec_mutations.py", "tools/a1.py")
    return {**files, **{path: (native.ROOT / path).read_bytes() for path in paths}}


def prepare(scope, inputs):
    trials = list(prefix_log.trials())
    data = b"".join(map(encode, trials))
    steps = sum(len(t["steps"]) for t in trials)
    require(steps == 3312 and sha256(canonical(trials)).hexdigest() == scope["corpus"],
            "different recovery schedules")
    controls = variants(inputs["log.rs"])
    require(controls.keys() == COUNTS.keys() and len(set(controls.values())) == 4,
            "missing recovery intervention")
    reports, answers = {}, {}
    original = [trace(t) for t in trials]
    endpoint_bytes = b"".join(canonical(endpoints(row)) for row in original)
    require(sha256(endpoint_bytes).hexdigest() == scope["expected"], "different recovery endpoints")
    bound = dict(inputs, data=data, scope=canonical(scope),
                 settings=canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True]))
    for name, code in controls.items():
        rows = [trace(t, expose=name in ("expose", "both"), skip=name in ("skip", "both"))
                for t in trials]
        reports[name] = compare(original, rows, trials, COUNTS[name])
        answers[name] = b"".join(map(canonical, rows))
        bound[name + ".rs"] = code
        bound[name + ".jsonl"] = answers[name]
    require(max(len(data), sum(map(len, answers.values()))) <= native.MAX_PACKET, "recovery corpus too large")
    report = dict(subject=replay.identity(bound), log=scope["subject"], trials=TOTAL, steps=steps,
                  results=reports)
    return data, controls, answers, report


def exercise(scope, work, stage, execute, run):
    with phase(PHASE) as details:
        inputs = sources()
        data, controls, answers, report = prepare(scope, inputs)
        proof = stage("RecoveryTrace")
        expected = b"".join(answers.values())
        prefix_log.check(expected, execute(proof, cwd=work, limit=len(expected)))
        unit, packet = work / "log.rs", work / "recovery.bin"
        packet.write_bytes(data)
        driver = inputs["corpus.rs"].decode("ascii").split("\n")
        for name, code in controls.items():
            unit.write_bytes(code)
            answer = answers[name]
            debug, optimized = a1.rust_outputs(run, work, driver, len(answer))
            require(debug == optimized == answer, "Rust recovery trace mismatch")
            if name == "original":
                binary = work / "tests"
                run("rustc", "--edition=2024", "--target", native.HOST, "--test", work / "__driver.rs",
                    "-o", binary, cwd=work)
                run(binary, cwd=work)
            require(packet.read_bytes() == data and unit.read_bytes() == code
                    and (work / "__driver.rs").read_bytes() == inputs["corpus.rs"], "changed recovery inputs")
        require(inputs == sources() and (work / proof).read_bytes() == inputs["lean/" + proof]
                and (work / "PrefixLog.lean").read_bytes() == (native.ROOT / "lean/PrefixLog.lean").read_bytes()
                and sha256((work / "cuts.json").read_bytes()).hexdigest() == scope["corpus"],
                "changed recovery replay")
        details.update(report)
        print("Recovery guarantees " + json.dumps(report["results"], sort_keys=True), flush=True)


def validate(observed):
    scope, _ = prefix_log.measurement(native.ROOT, *prefix_log.inputs())
    require(all(canonical(observed.get(name)) == canonical(scope) for name in prefix_log.PHASES),
            "unbound recovery measurements")
    expected = prepare(scope, sources())[-1]
    require(canonical(observed.get(PHASE)) == canonical(expected), "stale recovery comparison")
