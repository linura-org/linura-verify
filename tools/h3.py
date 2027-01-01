"""H3 guard repair on a frozen R0 caller contract, with data-only counterexample feedback."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from tools import h1, h2, native, r0, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import ROOT, read_json, require

PHASE = "h3.guard"
CREDIT = f"crates/{native.PACKAGE}/src/credit.rs"
CONTRACT = "contracts/arithmetic-v1.json"
MODULES = ("R0", "SourceUnits", "SourceClaims", "SourceBridge", "H3")
IMPORTS = (*native.MODEL_MODULES, "ProofReplay", *MODULES, "H3Replay")
DRIVERS = (*native.DRIVER_INPUTS, "tools/h1.py", "tools/h2.py", "tools/h3.py", "tools/h3.rs", "tools/r0.py",
           "tools/evidence.py", "rust-toolchain.toml", CREDIT, CONTRACT)
ORDER = (2, 0, 1)
EDITS = (b"(room - 1u8)", b"room", b"(room + 1u8)")
RESULTS = (("underflow", [255, 0]), ("checked", []), ("overflow", [0, 0]))
FLAGS = ("--edition=2024", "-Funsafe_code", "-Dwarnings", "-Coverflow-checks=yes", "-Cpanic=unwind")


def digest(raw):
    return sha256(raw).hexdigest()


def checker():
    return replay.identity({name: (ROOT / name).read_bytes() for name in
                            (*DRIVERS, *(f"lean/{m}.lean" for m in IMPORTS))})


def parse(data):
    # Compare exact bytes. Never accept parameters, source text or an alternate precondition.
    require(type(data) is bytes, "invalid H3 proposal")
    for code in ORDER:
        if data == canonical([code, 0, 255]):
            return code
    raise ValueError("unknown guard or changed H3 domain")


def candidate(root, code):
    require(type(code) is int and code in ORDER, "unknown H3 guard")
    model = r0.checked_models(read_json(root / CONTRACT, integer_only=True), native.ENTRIES)["credit"]
    raw = (root / CREDIT).read_bytes()
    r0.check_source(raw, "credit", model)
    require(raw.count(b"> room {") == 1 and model["result"][2] == ["slot", 2], "guard moved")
    source = raw.replace(b"> room {", b"> " + EDITS[code] + b" {")
    if code != 1:
        model["result"][2] = ["add" if code == 2 else "sub", ["slot", 2], ["byte", 1]]
    r0.check_source(source, "credit", model)
    return source


def record(code, raw):
    reason, inputs = RESULTS[code]
    return dict(code=code, reason=reason, inputs=inputs, source=digest(raw), axioms=["propext"])


def verify(work, isolated, snapshot, data, raw, timeout):
    code = parse(data)
    require(all(path.read_bytes() == value for path, value in snapshot.items()), "changed H3 request")
    (work / "candidate.rs").write_bytes(raw)
    (work / "hint.json").write_bytes(data)
    for name in ("checked.json", "inventory.json"):
        (work / name).write_bytes(b"")
    isolated("H3Replay.lean", timeout=timeout)
    require(native.read_packet(work / "checked.json", completed=True) == data
            and (work / "candidate.rs").read_bytes() == raw, "stale H3 output")
    report = replay.read_inventory(work)
    expected = record(code, raw)
    require(type(report) is dict and "source" not in report
            and canonical(dict(report, source=digest(raw))) == canonical(expected), "H3 replay disagreement")
    return expected


def reject_narrowing(work, isolated, original):
    (work / "candidate.rs").write_bytes(original)
    (work / "hint.json").write_bytes(canonical([2, 1, 255]))
    outputs = [work / name for name in ("checked.json", "inventory.json")]
    for item in outputs:
        item.write_bytes(b"")
    try:
        isolated("H3Replay.lean")
    except subprocess.CalledProcessError as exc:
        require(b"error: changed H3 domain" in (exc.output or b"") and not any(p.stat().st_size for p in outputs),
                "wrong H3 rejection")
        return
    raise ValueError("excluded counterexample accepted")


def search(goal, propose, consume, confirm):
    feedback, trace = [], []

    def export(attempt, timeout):
        require(attempt.request == goal, "changed H3 goal")
        return propose(canonical(feedback), timeout)

    def check(data, timeout):
        item = consume(data, timeout)
        trace.append(item)
        if item["inputs"]:
            feedback.append(item["inputs"][0])
        return item["reason"]

    require(callable(confirm), "missing H3 offline replay")
    result, attempts = h1.search(goal, export, check, confirm=confirm, retry_on=("overflow", "underflow"))
    require(result is not None, f"H3 unresolved: {attempts}")
    return attempts, trace


def differential(out, sources, run):
    with TemporaryDirectory(dir=out) as directory:
        work = Path(directory)
        shutil.copyfile(ROOT / "tools/h3.rs", work / "driver.rs")
        for code, name in zip(ORDER, ("high", "low", "repaired"), strict=True):
            (work / f"{name}.rs").write_bytes(sources[code])
        for opt in (0, 3):
            run("rustc", *FLAGS, f"-Copt-level={opt}", "driver.rs", "-o", f"guard{opt}", cwd=work)
            require(run(str(work / f"guard{opt}"), cwd=work, limit=256) == b"2 panics, 65536 returns\n",
                    "H3 Rust differential failed")


def exercise(compiler, source, work, baseline, run):
    # Import the already built H1 consumer, with its producer retired.
    stage, build, isolated, _ = native.lean_tools(compiler, source, work)
    for module in MODULES:
        build(module)
    stage("H3Replay")
    (work / "proofs.json").write_bytes(baseline)
    snapshot = {work / f"{m}.lean": (ROOT / f"lean/{m}.lean").read_bytes() for m in IMPORTS}
    snapshot[work / "proofs.json"] = baseline
    sources = {i: candidate(source.parent, i) for i in ORDER}
    require(all(sources[i] == candidate(ROOT, i) for i in ORDER), "changed H3 source")
    policy = checker()
    goal = h1.Request(policy, (("H3.contract", digest(baseline)),))
    reject_narrowing(work, isolated, sources[2])

    def consume(data, timeout):
        return verify(work, isolated, snapshot, data, sources[parse(data)], timeout)

    with phase(PHASE, checker=policy, packet=digest(baseline)) as details:
        with ExitStack() as producer:
            draft = Path(producer.enter_context(TemporaryDirectory(dir=work.parent)))
            stage_worker, _, worker, _ = native.lean_tools(compiler, source, draft)
            module = stage_worker("H3Export")
            script = (draft / module).read_bytes()
            require(script == (ROOT / "lean" / module).read_bytes(), "stale H3 worker")
            details["producer"] = digest(script)

            def propose(feedback, timeout):
                return h2.propose_hint(draft, worker, module, feedback, timeout)

            def confirm(data, timeout):
                # Retire the only proposal workspace before a fresh restricted replay.
                producer.close()
                require(not draft.exists(), "H3 producer remained")
                details["offline"] = consume(data, timeout)
                return details["offline"]["reason"]

            attempts, trace = search(goal, propose, consume, confirm)
        differential(work.parent, sources, run)
        details.update(attempts=attempts, trace=trace, rust=[0, 3])
        validate_trace(details, digest(baseline))


def validate(observed):
    require(PHASE in observed, "missing H3 campaign")
    validate_trace(observed[PHASE], observed["m0.cold"]["packet"])


def validate_trace(details, packet):
    trace = [record(code, candidate(ROOT, code)) for code in ORDER]
    attempts = []
    for number, code in enumerate(ORDER, 1):
        data = canonical([code, 0, 255])
        attempts.append(dict(number=number, parent=number - 1 or None, proof_bytes=len(data),
                             packet=digest(data), reason=RESULTS[code][0]))
    expected = dict(checker=checker(), packet=packet, attempts=attempts, trace=trace,
                    producer=digest((ROOT / "lean/H3Export.lean").read_bytes()),
                    offline=trace[-1], rust=[0, 3])
    require(canonical(details) == canonical(expected), "H3 repair scope changed")
