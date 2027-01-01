"""Measure serial and paired H2 searches on known inputs. Never supply an admission result."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import evidence, h1, h2, h5, native, replay, suite  # noqa: E402
from tools.repository import require  # noqa: E402


def freeze(inputs, script):
    checker = replay.identity(inputs)
    goals = {provider: sha256(evidence.canonical(h2.request(checker, provider).roots)).hexdigest()
             for provider in h2.PROVIDERS}
    contract = replay.identity({"goals": evidence.canonical(goals), "policy": checker.encode(),
                                "pins": evidence.canonical(native.lean_pin())})
    expected = dict(checker=checker, contract=contract, goals=sorted(goals.values()),
                    seed=sha256(h2.SEED + script).hexdigest(), held_out=False, strategies=["scripted"],
                    budget=dict(elapsed_ns=len(goals) * h1.SECONDS * 10**9, inference_tokens=0,
                                inference_microusd=0, proof_bytes=len(goals) * h1.BYTE_LIMIT))
    return expected, goals


def consumer(folder, compiler, sources, snapshot, checker, provider):
    request = h2.request(checker, provider)
    work = folder / provider
    work.mkdir()
    required = {work / path: data for path, data in snapshot.items()}
    for path, data in required.items():
        path.write_bytes(data)
    (work / "provider").write_text(provider, encoding="ascii")
    _, _, isolated, _ = native.lean_tools(compiler, sources, work)

    def observe(packet, timeout):
        return h2.check_hint(work, isolated, "H2Replay.lean", required, checker, request, provider, packet, timeout)

    return request, observe, required


def search(folder, compiler, sources, script, snapshot, context, provider, goal, worker, origin):
    """No proposal, feedback file, writable kernel state or deadline is shared between goals."""
    request, observe, required = consumer(folder, compiler, sources, snapshot, context["checker"], provider)
    attempts, starts, answers = [], [], []

    with ExitStack() as producers:
        draft = Path(producers.enter_context(TemporaryDirectory(dir=folder)))
        stage, _, export, _ = native.lean_tools(compiler, sources, draft)
        module = stage("H2Export")
        require((draft / module).read_bytes() == script, "different producer")

        def propose(feedback, timeout):
            starts.append(dict(worker=worker, offset_ns=monotonic_ns() - origin))
            return h2.propose_hint(draft, export, module, feedback, timeout)

        def verify(packet, timeout):
            before = monotonic_ns()
            reason, witness = observe(packet, timeout)
            after = monotonic_ns()
            # Preservation and descent refute hints, never the caller theorem.
            outcome = "invalid" if reason in h2.RETRIES else reason
            attempts.append(dict(goal=goal, number=len(attempts)+1, reason=outcome, status=h5.OUTCOMES[outcome],
                                 packet=sha256(packet).hexdigest(), proof_bytes=len(packet), inference_tokens=0,
                                 inference_microusd=0, replay_ns=after-before,
                                 elapsed_ns=after-origin-starts[-1]["offset_ns"]))
            answers.append(dict(reason=reason, witness=witness, hint=h2.parse(packet)))
            return reason, witness

        def confirm(packet, timeout):
            producers.close()
            require(not draft.exists() and attempts[-1]["packet"] == sha256(packet).hexdigest(),
                    "producer survived or confirmation input changed")
            before = monotonic_ns()
            require(observe(packet, timeout) == ("checked", None), "producer-free replay disagreement")
            after = monotonic_ns()
            attempts[-1]["replay_ns"] += after - before
            attempts[-1]["elapsed_ns"] = after - origin - starts[-1]["offset_ns"]
            return "checked"

        if provider == "original":
            packet, trace = h1.search(request, lambda attempt, timeout: propose(h2.SEED, timeout),
                                      lambda data, timeout: verify(data, timeout)[0], confirm=confirm)
            require(packet == h2.SEED and len(trace) == 1, f"original search unresolved {trace}")
        else:
            packet, trace, transitions = h2.repair(request, h2.SEED, propose, verify, confirm)
            require(packet is not None, f"repair unresolved {trace}")
            h2.validate_trace(dict(attempts=trace, transitions=transitions))
        require(all(p.read_bytes() == data for p, data in required.items()), "changed checker snapshot")
    observations = []
    for row, receipt, answer in zip(attempts, trace, answers, strict=True):
        require(row["packet"] == receipt["packet"] and row["number"] == receipt["number"]
                and answer["reason"] == receipt["reason"] and row["proof_bytes"] == receipt["proof_bytes"],
                "inconsistent H2 feedback")
        observations.append(dict(goal=goal, packet=receipt["packet"], proof_bytes=receipt["proof_bytes"], **answer))
    return attempts, starts, observations


def recheck(root, compiler, sources, snapshot, context, goals, observations):
    """Reconstruct and check every attempted packet again after both worker and producer teardown."""
    with TemporaryDirectory(dir=root) as folder:
        consumers = {goal: consumer(Path(folder), compiler, sources, snapshot, context["checker"], provider)[1]
                     for provider, goal in goals.items()}
        for row in observations:
            packet = evidence.canonical(row["hint"])
            require(len(packet) == row["proof_bytes"] and sha256(packet).hexdigest() == row["packet"],
                    "different offline packet")
            require(consumers[row["goal"]](packet, h1.SECONDS) == (row["reason"], row["witness"]),
                    "worker-free replay disagreement")


def collect(root, slots, compiler, sources, script, snapshot, context, goals):
    origin = monotonic_ns()
    record = dict(format=h5.FORMAT, strategy="scripted", context=context, human_effort_ns=None, attempts=[])
    starts, observations = [], []
    with TemporaryDirectory(dir=root) as directory, ThreadPoolExecutor(max_workers=slots) as pool:
        tasks = [pool.submit(search, Path(directory), compiler, sources, script, snapshot, context, provider,
                             goal, index % slots, origin) for index, (provider, goal) in enumerate(goals.items())]
        for task in tasks:
            attempts, clocks, answers = task.result()
            record["attempts"].extend(attempts)
            starts.extend(clocks)
            observations.extend(answers)
    end = monotonic_ns()
    recheck(root, compiler, sources, snapshot, context, goals, observations)
    finished = monotonic_ns()
    record["elapsed_ns"] = finished - origin
    return dict(record=record, starts=starts), observations, finished - end


def experiment(root, compiler):
    """Build the frozen checker once. Keep search, checks and producer retirement inside each clock."""
    require(suite.workers() >= 2 and not suite.memory_busy(), "need capacity for two workers")
    inputs = h2.checker_inputs()
    sources = native.ROOT / "lean"
    script = (sources / "H2Export.lean").read_bytes()
    context, goals = freeze(inputs, script)
    start = monotonic_ns()
    built = root / "checker"
    built.mkdir()
    stage, build, _, _ = native.lean_tools(compiler, sources, built)
    for name in (*h2.IMPORTS, "H2"):
        build(name)
        require((built / f"{name}.lean").read_bytes() == inputs[f"lean/{name}.lean"], "different H2 source")
    entry = stage("H2Replay")
    require((built / entry).read_bytes() == inputs["lean/H2Replay.lean"], "different H2 driver")
    snapshot = {p.name: p.read_bytes() for p in built.iterdir()}
    setup = monotonic_ns() - start
    plans, observations, confirmations = [], [], []
    for slots in (1, 2):
        require(slots == 1 or (suite.workers() >= 2 and not suite.memory_busy()), "insufficient second slot")
        result, rows, confirmation = collect(root, slots, compiler, sources, script, snapshot, context, goals)
        plans.append(result)
        confirmations.append(confirmation)
        observations.append(rows)
        require(inputs == h2.checker_inputs() and script == (sources / "H2Export.lean").read_bytes()
                and freeze(inputs, script) == (context, goals), "changed study inputs")
    require(evidence.canonical(observations[0]) == evidence.canonical(observations[1]),
            "worker schedules changed replay observations")
    replays = {}
    for row in observations[0]:
        key = context["checker"], context["contract"], row["goal"], row["packet"]
        outcome = "invalid" if row["reason"] in h2.RETRIES else row["reason"]
        require(key not in replays, "duplicate H2 replay")
        replays[key] = outcome, row["proof_bytes"]
    report = h5.compare_workers(*plans, expected=context, replays=replays, calibration=True)
    for width, duration in zip(("serial", "parallel"), confirmations, strict=True):
        require(0 < duration <= report[width]["overhead_ns"], "invalid independent replay duration")
        report[width]["worker_free_ns"] = duration
    require(report["overlap_observed"], "no measured overlap between attempts")
    return dict(report, samples=plans, observations=observations[0], setup_ns=setup,
                producer=sha256(script).hexdigest(), checker_files=replay.identity(snapshot))


def main():
    if sys.argv[1:] != ["--compare"]:
        sys.exit("usage: python3 -I -B tools/h5_workers.py --compare")
    try:
        with TemporaryDirectory(prefix="h5-workers-") as directory:
            root = Path(directory).resolve()
            version, digest, archive = native.lean_pin()
            compiler = native.extract_lean(root, version, digest, archive, consumer=True)
            native.check_version(compiler, f"Lean (version {version},", {"PATH": "/usr/bin:/bin"}, root)
            result = experiment(root, compiler)
    except ValueError as error:
        if str(error).startswith(("original search unresolved ", "repair unresolved ")):
            print(error, file=sys.stderr)
        sys.exit("Incomplete worker calibration")
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"Incomplete worker calibration ({type(error).__name__})")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
