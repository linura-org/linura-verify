"""Fresh group 8 consumers. This coordinator is never staged in a consumer."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import benchmark, evidence, native, portable_checks, repository, storage, suite, verification
from tools.benchmark import phase
from tools.repository import require

# Declaration order controls reporting. The recovery chain keeps the original
# store. The other workers have no writable directory or compiler in common.
JOBS = {
    "model": ("m0.cold",),
    "j12": ("j12.cold",),
    "source": ("r0.cold",),
    "recovery": ("r0.stored", "s0.compare", "s4.reproduction", "r0.migrate", "r0.evaluate",
                 "r0.deny.plan_mismatch", "r0.deny.invalid_input_or_evidence", "r0.deny.stale_receipt",
                 "r0.deny.revoked", "r0.deny.trust_expired_or_not_yet_valid", "r0.deny.trust_missing"),
    "matrix": ("i4.matrix",),
    "history": ("i5.history",),
    "qualification": ("r0.qualification",),
    "invalidation": ("r0.invalidation",),
    "refutation": ("r0.refutation",),
}
PREPARE = ("r0.standalone_plan", "r0.plan", "r0.direct_store", "s0.transport")
SECONDS = dict(model=20, j12=30, source=26, recovery=80, matrix=24, history=80, qualification=27, invalidation=27, refutation=26)
# Per simultaneous extraction, include the pinned runtime and scratch.
# A sealed archive occupies memory only until tar exits. A shortfall never removes a job or changes its checks.
EXTRACTION = 2816 << 20
RESERVE = 256 << 20
ABSENT = ("tools/benchmark.py", "tools/cold.py", "tools/suite.py", "tools/workgroup.py",
          "tools/platform_checks.py", "lean/Workgroup.lean", "lean/LaunchUse.lean", "lean/LaunchReplay.lean",
          "lean/ArithmeticProofs.lean", "lean/ProofExport.lean", "lean/ProofWriter.lean")
COMMAND = (sys.executable, "-I", "-B")


def inputs(root, *, model=False):
    if model:
        native.copy_inputs(root, (*native.DRIVER_INPUTS, *(f"lean/{m}.lean" for m in native.CONSUMER)))
    else:
        native.copy_inputs(root, native.CONSUMER_INPUTS)
    require(all(not (root / name).exists() for name in ABSENT), "unexpected cold consumer dependency")


def environment(root, *, model=False):
    scratch = root / "scratch"
    scratch.mkdir(mode=0o700, exist_ok=True)
    env = dict(HOME=str(Path.home()), PATH="/usr/bin:/bin", LANG="C.UTF-8", TMPDIR=str(scratch))
    if not model:
        env.update({key: os.environ[key] for key in ("PATH", "RUSTUP_HOME") if key in os.environ})
    return env


def cli(root, env):
    def call(*args):
        return native.run_tool([*COMMAND, "tools/verify.py", *args, "--json"],
                               env=env, cwd=root, timeout=600, limit=evidence.MAX_RECORD)

    return call


def source(root, env, command):
    output = native.run_tool([*COMMAND, "tools/repository.py", command],
                             env=env, cwd=root, timeout=600, limit=256 * 1024)
    print(output.decode("utf-8"), end="", flush=True)
    plan = native.check_source_output(output, planning=command == "plan-source")
    line, = (line for line in output.splitlines() if line.startswith(b"R0 plan "))
    return plan, line


@dataclass(frozen=True)
class Trial:
    plans: dict
    line: bytes
    planned: bytes
    checked: bytes
    packet: bytes
    transported: dict

    def scope(self):
        return dict(plan=verification._plan_id(self.plans), entries=len(self.plans),
                    goals=sum(len(p["graph"]["nodes"]) for p in self.plans.values()),
                    packet=sha256(self.packet).hexdigest(), proof_bytes=len(self.packet))


def prepare(root, data):
    """The CLI and build independently plan before either can rely on a saved report."""
    inputs(root)
    env = environment(root)
    call = cli(root, env)
    packet = root / "target" / native.PACKET.name
    require(not packet.exists(), "packet installed before planning")
    with phase("r0.standalone_plan") as details:
        plans, line = source(root, env, "plan-source")
        details["plan"] = verification._plan_id(plans)
    native.publish_packet(packet, data)
    supplied = root / "reviewed.json"
    original = native.read_packet(packet)
    require(original == data, "changed proof packet")
    packet.rename(supplied)
    context = dict(plan=verification._plan_id(plans), entries=len(plans),
                   goals=sum(len(p["graph"]["nodes"]) for p in plans.values()))
    with phase("r0.plan", **context):
        planned = call("plan")
        require(sha256(planned).hexdigest() == context["plan"], "CLI and build plans differ")
    (root / "plan.json").write_bytes(planned)
    context.update(packet=sha256(original).hexdigest(), proof_bytes=len(original))
    with phase("r0.direct_store", **context) as details:
        checked = call("replay", "--packet", supplied.name, "--expect-plan", "plan.json", "--store", "evidence")
        details["manifest_bytes"] = len(checked)
    saved = root / "evidence" / storage.manifest_name(checked)
    require(saved.read_bytes() == checked, "stored manifest differs from replay")
    transported = portable_checks.prepare(verification.inspect_snapshot(saved), original)
    supplied.unlink()
    require(not packet.exists(), "replay installed or generated a packet")
    return Trial(plans, line, planned, checked, original, transported)


def recover(root, call, saved, trial):
    from tools import reproduction_checks, trust_checks

    context = trial.scope()
    packet = root / "target" / native.PACKET.name
    require(not packet.exists() and not (root / "reviewed.json").exists(), "unexpected recovery packet")
    with phase("r0.stored", **context, manifest_bytes=len(trial.checked)):
        restored = call("replay", "--from-store", str(saved.relative_to(root)))
        require(restored == trial.checked, "stored and direct cold replay differ")
    fresh = json.loads(restored, object_pairs_hook=repository.unique_object)
    portable_checks.check(trial.transported, fresh, trial.packet, trial.plans)
    print("Stored and direct cold replay agree without the producer or original packet.", flush=True)
    # Bind the direct plan and retained manifest used to prepare these runs.
    # These are single-host test records and give no independent Q01 evidence.
    receipts = (evidence.canonical(dict(mode="direct", plan=sha256(trial.planned).hexdigest())),
                evidence.canonical(dict(mode="stored", manifest=sha256(trial.checked).hexdigest())))
    reproduction_checks.exercise(trial.checked, restored, trial.packet, dict(context, host_receipts=receipts))
    trust_checks.recover(root, call, saved, context)
    require(not packet.exists(), "replay installed or generated a packet")


def qualify(root, call, saved, trial):
    (root / "plan.json").write_bytes(trial.planned)
    (root / "replay.json").write_bytes(trial.checked)
    for operation in ("plan", "replay"):
        snapshot = verification.inspect_snapshot(root / f"{operation}.json")
        require(snapshot["operation"] == operation and snapshot["plans"] == trial.plans,
                "CLI and build plans differ")
    for args in (("explain", "replay.json"), ("diff", "plan.json", "replay.json")):
        expected = getattr(verification, args[0])(*(root / name for name in args[1:]))
        require(call(*args) == evidence.canonical(expected), "CLI and library reports differ")
    print("Offline CLI matched the library and replayed an explicit packet against the saved plan.", flush=True)
    native.copy_inputs(root, ("ARCHITECTURE.md", "ROADMAP.md", "docs/qualification.md"))
    with phase("r0.qualification", **trial.scope()):
        try:
            call("qualify", "--expect-plan", "plan.json", "--from-store", str(saved.relative_to(root)))
        except subprocess.CalledProcessError as exc:
            require(exc.returncode == verification.STATUS["INCONCLUSIVE"]
                    and exc.output == evidence.canonical(verification.qualification_gaps(snapshot)),
                    "incorrect qualification report")
            print("Qualification withheld after fresh replay.", flush=True)
        else:
            raise ValueError("experimental replay incorrectly qualified")


def invalidate(root, call, saved, trial):
    # Change a shared input without changing the arithmetic. The old manifest
    # must fail before replay, but the proof bytes remain useful in a fresh run.
    cases = root / "contracts/source-cases.json"
    prior = cases.read_bytes()
    try:
        cases.write_bytes(prior + b"\n")
        try:
            call("replay", "--from-store", str(saved.relative_to(root)))
        except subprocess.CalledProcessError as exc:
            error = dict(format=verification.FORMAT, operation="error", reason="PLAN_MISMATCH")
            require(exc.returncode == 2 and exc.output == evidence.canonical(error),
                    "stored replay failed outside the plan check")
        else:
            raise ValueError("stale replay passed")
        revised = root / "revised.json"
        revised.write_bytes(call("replay", "--store", "evidence"))
        changes = verification.diff(saved, revised)["entries"]
        portable_checks.reject_stale(trial.transported, verification.inspect_snapshot(revised), trial.packet)
        for entry in native.ENTRIES:
            require(set(changes[entry]["invalidated"]) == set(trial.plans[entry]["statements"]),
                    "partial invalidation of shared input")
        require(len(list(saved.parent.glob("proof-*.json"))) == 1 and saved.read_bytes() == trial.checked,
                "identical proof duplicated or history changed")
        print("Shared input changed. Both graphs rechecked with one stored proof.", flush=True)
    finally:
        cases.write_bytes(prior)


def refute(root, env, plans):
    path = root / "contracts/source-cases.json"
    changed = repository.read_json(path, integer_only=True)
    row = changed["remaining"][0]
    row[2] = (row[2] + 1) % 256
    path.write_text(json.dumps(changed), encoding="ascii")
    try:
        native.run_tool([*COMMAND, "tools/repository.py", "verify-source"], env=env, cwd=root,
                        timeout=600, limit=256 * 1024, capture_errors=True)
    except subprocess.CalledProcessError as exc:
        output = exc.output or b""
        revised = native.check_source_output(output, planning=True)["remaining"]
        require(b"unproved remaining clause" in output
                and revised["request"]["contract"] != plans["remaining"]["request"]["contract"]
                and revised["statements"]["F"]["cases"] == changed["remaining"]
                and b"R0 correspondence " not in output
                and b"R0 evaluations " not in output and b"ACCEPTED" not in output,
                "changed contract failed outside the clause check or leaked a decision")
        print("Changed remaining contract rejected without a source decision.", flush=True)
    else:
        raise ValueError("wrong required result passed source replay")


def j12_consumer(root, plans, expected):
    """Run the same cold comparison in the worker and the independent command."""
    from tools import cold_selection

    require(not root.exists() and not root.is_symlink(), "existing J12 consumer directory")
    # Reject oversized inputs before creating a partial consumer tree.
    files = cold_selection.inputs(native.ROOT)
    root.mkdir()
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    require(all(not (root / name).exists() for name in ABSENT), "unexpected J12 producer input")
    return cold_selection.consume(root, plans, expected)


def run_job(name, root, trial):
    if name == "j12":
        from tools import cold_selection
        with phase("j12.cold") as details:
            expected = evidence.canonical(cold_selection.plan(native.ROOT, trial.plans))
            details.update(j12_consumer(root, trial.plans, expected))
        return
    if name != "recovery":
        inputs(root, model=name == "model")
    env = environment(root, model=name == "model")
    packet = root / "target" / native.PACKET.name
    if name in ("model", "source", "refutation"):
        native.publish_packet(packet, trial.packet)
        if name == "model":
            with phase("m0.cold", packet=sha256(trial.packet).hexdigest(), proof_bytes=len(trial.packet)):
                native.run_tool([*COMMAND, "tools/repository.py", "verify"], env=env, cwd=root, timeout=600)
        elif name == "source":
            with phase("r0.cold", **trial.scope()):
                _, replayed = source(root, env, "verify-source")
                require(replayed == trial.line, "standalone and replay plans differ")
        else:
            with phase("r0.refutation", **trial.scope()):
                refute(root, env, trial.plans)
        return
    if name in ("matrix", "history"):
        from tools import i4, i5
        if name == "matrix":
            i4.check_interface(root, cli(root, env))
        else:
            native.copy_inputs(root, [k for k in i4.INPUTS if k not in native.CONSUMER_INPUTS])
            i5.check_interface(root, cli(root, env))
        return
    saved = root / "evidence" / storage.manifest_name(trial.checked)
    if name == "recovery":
        recover(root, cli(root, env), saved, trial)
        return
    # Rematerialize candidate bytes only. No approval, policy, trust receipt,
    # compiler output or prior verdict is installed in these checkouts.
    native.publish_packet(packet, trial.packet)
    storage.commit(saved.parent, trial.packet, trial.checked)
    if name == "qualification":
        qualify(root, cli(root, env), saved, trial)
    elif name == "invalidation":
        with phase("r0.invalidation", **trial.scope()):
            invalidate(root, cli(root, env), saved, trial)
    else:
        raise ValueError("unknown cold job")


def worker(name, base, trial):
    rows = []
    try:
        with benchmark.collect(rows), suite.track(8, "cold." + name):
            start = monotonic_ns()
            run_job(name, base / name, trial)
            end = monotonic_ns()
            require(tuple(row["phase"] for row in rows) == JOBS[name], "wrong cold phase inventory")
        return name, rows, (start, end), None
    except BaseException as error:
        return name, rows, None, error


def slots(base):
    if not hasattr(os, "memfd_create") or not native.replay_members(*native.lean_pin()[:2]):
        return 1
    free = shutil.disk_usage(base).free
    return min(suite.workers(), max(1, (free - RESERVE) // EXTRACTION))


def io_busy():
    """Avoid another large extraction when Linux reports sustained I/O stalls."""
    try:
        rows = Path("/proc/pressure/io").read_text(encoding="ascii").splitlines()
        fields = next(line.split() for line in rows if line.startswith("some "))
        percent = float(dict(field.split("=", 1) for field in fields[1:])["avg10"])
    except FileNotFoundError:
        # Older kernels have no PSI. Retain the CPU, disk and memory limits.
        return False
    except (OSError, ValueError, KeyError, StopIteration):
        return True
    return not 0 <= percent < 35


def ordered(measured):
    order = []
    for name in JOBS:
        order.append(name)
        if name == "source":
            order.append("prepare")
    return [row for name in order if name in measured for row in measured[name]]


def validate(rows):
    """Require the same exact phase inventory and source bindings in either mode."""
    from tools.measurement_scope import linked

    expected = ordered(dict(JOBS, prepare=PREPARE))
    selected = [row for row in rows if row["phase"] in expected or row["phase"].startswith("r0.")]
    require([row["phase"] for row in selected] == expected, "incomplete or reordered cold replay")
    suite.check_rows(selected, set())
    scope = {row["phase"]: row["details"] for row in selected}
    controls = ("r0.qualification", "r0.invalidation", "r0.refutation")
    reports = ("r0.direct_store", "r0.cold", "r0.stored", "r0.migrate", "r0.evaluate", *controls)
    linked(scope, ("r0.standalone_plan", "r0.plan", *reports), digests=("plan",))
    linked(scope, ("m0.cold", *reports), digests=("packet",), counts=("proof_bytes",))
    linked(scope, ("r0.direct_store", "r0.stored"), counts=("manifest_bytes",))
    linked(scope, ("r0.plan", *reports), counts=("entries", "goals"))
    from tools import cold_selection
    linked(scope, ("r0.plan", "j12.cold"), digests=("plan",), counts=("entries",))
    scanner = cold_selection.contract(cold_selection.inputs(native.ROOT))
    expected_j12 = cold_selection.scope(scope["r0.plan"]["plan"], scanner)
    require(benchmark.comparable(scope["j12.cold"]) == benchmark.comparable(expected_j12),
            "incomplete cold construction evidence")
    portable_checks.validate(scope)
    linked(scope, ("r0.direct_store", "s4.reproduction"), digests=("plan", "packet"), counts=("entries",))
    require(benchmark.comparable(scope["i4.matrix"]) == benchmark.comparable(dict(entries=5))
            and benchmark.comparable(scope["i5.history"]) == benchmark.comparable(dict(revisions=2, targets=2)),
            "incomplete comparison workload")
    for name in JOBS["recovery"][5:]:
        require(benchmark.comparable(scope[name]) == benchmark.comparable(scope["r0.evaluate"]),
                "wrong cold recovery denial scope")


def schedule(base, trial, prepared):
    completed = {}
    count = slots(base)
    io_backoffs = 0

    def pressure():
        nonlocal io_backoffs
        if suite.memory_busy():
            return True
        if io_busy():
            io_backoffs += 1
            return True
        return False

    try:
        with ProcessPoolExecutor(max_workers=count, mp_context=multiprocessing.get_context("fork")) as pool:
            timing = suite.schedule(JOBS, {}, count,
                                    lambda job: pool.submit(worker, job, base, trial), completed,
                                    seconds=SECONDS, pressure=pressure, timed=True)
        timing["io_backoffs"] = io_backoffs
        require(completed.keys() == JOBS.keys(), "missing cold job")
        by_job = {name: result[0] for name, result in completed.items()}
        validate(ordered(dict(by_job, prepare=prepared)))
        print("Cold schedule " + json.dumps(timing, sort_keys=True), flush=True)
        return timing
    finally:
        # Keep every existing measurement in its original relative order,
        # regardless of process completion order. Preserve failed attempts.
        measured = {name: result[0] for name, result in completed.items()}
        measured["prepare"] = prepared
        benchmark.append_groups([ordered(measured)])


def exercise(data):
    """The build, producer and compiler have already been released."""
    with TemporaryDirectory(prefix="linura-consumer-") as directory:
        base = Path(directory).resolve()
        root = base / "recovery"
        rows = []
        try:
            with benchmark.collect(rows):
                trial = prepare(root, data)
            require(tuple(row["phase"] for row in rows) == PREPARE, "wrong cold preparation inventory")
            suite.check_rows(rows, set())
        except BaseException:
            benchmark.append_groups((rows,))
            raise
        timing = schedule(base, trial, rows)
        native.check_snapshot(root, native.CONSUMER_INPUTS)
        return timing


def sample(folder, mode):
    """Measure setup separately. Destroy the producer before any measured consumer."""
    with TemporaryDirectory() as work:
        out = Path(work).resolve()
        version, digest, archive = native.lean_pin()
        compiler = native.extract_lean(out, version, digest, archive)
        native.check_version(compiler, f"Lean (version {version},", {"PATH": "/usr/bin:/bin"}, out)
        setup = []
        with benchmark.collect(setup):
            snapshot = suite.prepare_objects(compiler, native.ROOT, out)
        require(snapshot is not None and snapshot.origin == mode, "diagnostic mode not exercised")
        del snapshot
        with TemporaryDirectory(dir=out) as producer:
            data = native.lean_phase(compiler, native.ROOT / "lean", Path(producer))

    rows = []
    start, cpu = benchmark._clock()
    with benchmark.collect(rows):
        timing = exercise(data)
    end, used = benchmark._clock()
    validate(rows)
    require(rows[0]["details"]["packet"] == sha256(data).hexdigest(), "cold packet mismatch")
    folder.mkdir()
    # Only the measured packet and deterministic workload projection enter
    # this comparison. Both are diagnostics, never inputs to the next run.
    projection = [(r["phase"], r["outcome"], r["details"]) for r in rows]
    for name, payload in (("packet", data), ("scope", evidence.canonical(projection))):
        (folder / name).write_bytes(payload)
        (folder / name).chmod(0o644)
    return dict(preparation=setup[0], jobs=timing, cold_wall_ns=end - start, cold_cpu_ns=used - cpu,
                phases={row["phase"]: row["wall_ns"] for row in rows})


def compare():
    """An explicit local experiment. Never run this repetition inside mandatory CI."""
    from tools import artifact_equivalence

    workload = benchmark.workload(native.ROOT)
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        count = slots(root)
        require(count >= 2, "need capacity for two concurrent cold consumers")
        cache = root / "objects"
        cache.mkdir(mode=0o700)
        settings = dict(RUNNER_TEMP=str(root), LINURA_VERIFY_OBJECTS=str(cache), LINURA_VERIFY_JOBS="1")
        prior = {key: os.environ.get(key) for key in settings}
        try:
            os.environ.update(settings)
            serial = sample(root / "serial", "compiled")
            os.environ["LINURA_VERIFY_JOBS"] = str(count)
            parallel = sample(root / "parallel", "restored")
        finally:
            for key, value in prior.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        require(serial["preparation"]["details"]["digest"] == parallel["preparation"]["details"]["digest"],
                "different diagnostic objects")
        require(serial["jobs"]["slots"] == 1 and serial["jobs"]["overlap_ns"] == 0
                and parallel["jobs"]["slots"] >= 2 and parallel["jobs"]["overlap_ns"] > 0
                and parallel["jobs"]["occupied_ns"] > parallel["jobs"]["elapsed_ns"],
                "concurrency was not observed")
        agreement = artifact_equivalence.compare(root / "serial", root / "parallel")
        require(benchmark.workload(native.ROOT) == workload, "workload changed during comparison")
        return dict(workload=workload, serial=serial, parallel=parallel, agreement=agreement,
                    diagnostic_only=True, os_cache="uncontrolled")


def command(args):
    from tools import cold_selection

    if args == ["--compare"]:
        print("Cold comparison " + json.dumps(compare(), sort_keys=True))
    elif args == ["--j12-plan"]:
        plans = verification.plan()["plans"]
        sys.stdout.buffer.write(evidence.canonical(cold_selection.plan(native.ROOT, plans)))
    elif len(args) == 2 and args[0] == "--j12-replay":
        path = Path(args[1])
        selection = cold_selection.inspect(path)
        plans = verification.plan()["plans"]
        with TemporaryDirectory(prefix="linura-j12-") as work:
            result = j12_consumer(Path(work).resolve() / "consumer", plans, selection)
        require(cold_selection.inspect(path) == selection, "changed J12 selection")
        sys.stdout.buffer.write(evidence.canonical(dict(diagnostic_only=True, **result)))
    else:
        sys.exit("Usage: python3 -IB tools/cold.py --compare | --j12-plan | --j12-replay FILE")


if __name__ == "__main__":
    command(sys.argv[1:])
