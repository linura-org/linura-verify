"""H1 scripted search. Only the normal producer-free M0 consumer can check a candidate."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Protocol

from tools import native, replay
from tools.benchmark import phase
from tools.repository import require


@dataclass(frozen=True)
class Request:
    policy: str
    roots: tuple = replay.ROOTS


@dataclass(frozen=True)
class Attempt:
    request: Request
    number: int
    parent: int | None
    remaining_bytes: int


class Worker(Protocol):
    def __call__(self, attempt: Attempt, timeout: float) -> bytes: ...


# One chain, serial workers. Each restricted process also has isolate.py's hard limits.
ATTEMPTS = 3
SECONDS = 120
BYTE_LIMIT = 2 * native.MAX_PACKET


def search(request, worker: Worker, check, *, clock=monotonic, retry_on=("kernel", "axiom"), confirm=None):
    """Only explicit proof rejections permit retry. Preserve errors and quarantine."""
    deadline = clock() + SECONDS
    remaining = BYTE_LIMIT
    rows = []

    def time_left():
        left = deadline - clock()
        if left <= 0:
            raise TimeoutError("H1 search deadline")
        return left

    for number in range(1, ATTEMPTS + 1):
        attempt = Attempt(request, number, number - 1 if number > 1 else None, remaining)
        row = dict(number=number, parent=attempt.parent)
        rows.append(row)
        try:
            candidate = worker(attempt, time_left())
            require(type(candidate) is bytes, "expected proof bytes")
            size = len(candidate)
            row.update(proof_bytes=size)
            if not 0 < size <= min(native.MAX_PACKET, remaining):
                row.update(reason="size")
                break
            remaining -= size
            row.update(packet=sha256(candidate).hexdigest())
            reason = check(candidate, time_left())
            if reason == "checked" and confirm is not None:
                # Replay after retiring the producer is still part of the same chain.
                require(confirm(candidate, time_left()) == "checked", "offline replay disagreed")
            time_left()
        except (TimeoutError, subprocess.TimeoutExpired):
            row.update(reason="timeout")
            break
        require(reason == "checked" or reason in retry_on, "unknown check result")
        row.update(reason=reason)
        if reason == "checked":
            return candidate, rows
        # Reserve the full file limit before starting another restricted worker.
        if remaining < native.MAX_PACKET:
            break
    return None, rows


def replay_one(work, isolated, request, packet, timeout):
    """A fresh kernel process for each candidate. Diagnostics only classify rejections."""
    require(native.model_policy(native.ROOT, work) == request.policy and request.roots == replay.ROOTS,
            "H1 goal changed")
    path = work / "proofs.json"
    path.write_bytes(packet)
    require(native.read_packet(path) == packet, "candidate changed")
    outputs = [work / name for name in ("checked.json", "inventory.json")]
    for item in outputs:
        item.write_bytes(b"")
    try:
        isolated("CheckPacket.lean", timeout=timeout)
    except subprocess.CalledProcessError as exc:
        require(not any(item.stat().st_size for item in outputs), "rejected proof produced output")
        for reason, marker in (("kernel", b"kernel rejected proof"), ("axiom", b"forbidden axiom Classical.choice")):
            if b"error: Replay.credit: " + marker in (exc.output or b""):
                return reason
        raise
    require(native.read_packet(outputs[0], completed=True) == packet, "H1 stale output")
    replay.reconcile(replay.read_inventory(work), packet, request.policy, native.ROOT / "target/quarantine")
    return "checked"


def exercise(compiler, source, out, baseline, run_rust):
    with TemporaryDirectory(dir=out) as directory:
        work = Path(directory)
        stage, build, isolated, _ = native.lean_tools(compiler, source, work)
        for module in (*native.MODEL_MODULES, "ProofReplay"):
            build(module)
        stage("CheckPacket")
        goal = Request(native.model_policy(native.ROOT, work))

        def check(packet, timeout):
            return replay_one(work, isolated, goal, packet, timeout)

        with TemporaryDirectory(dir=out) as producer:
            draft = Path(producer)
            for module in native.MODEL_MODULES:
                name = module + ".olean"
                shutil.copyfile(work / name, draft / name)
            stage_proof, _, propose, _ = native.lean_tools(compiler, source, draft)
            for module in ("ArithmeticProofs", "ProofWriter"):
                native.compile_producer(draft, module, stage_proof, propose)

            def run(label, module, strategies):
                entry = stage_proof(module)

                def export(attempt, timeout):
                    require(attempt.request == goal, "wrong H1 request")
                    (draft / "strategy").write_text(strategies[attempt.number - 1], encoding="ascii")
                    path = draft / "proofs.json"
                    path.write_bytes(b"")
                    propose(entry, timeout=timeout)
                    return native.read_packet(path)

                # Keep durations out of the reproducible attempt details.
                counter = iter(range(1, ATTEMPTS + 1))

                def produce(attempt, timeout):
                    with phase(f"h5.{label}.export.{attempt.number}") as observation:
                        packet = export(attempt, timeout)
                        observation.update(packet=sha256(packet).hexdigest(), proof_bytes=len(packet))
                        return packet

                def consume(packet, timeout):
                    with phase(f"h5.{label}.check.{next(counter)}", policy=goal.policy,
                               packet=sha256(packet).hexdigest(), proof_bytes=len(packet)) as observation:
                        reason = check(packet, timeout)
                        observation.update(reason=reason)
                        return reason

                with phase("h1." + label, policy=goal.policy) as details:
                    candidate, rows = search(goal, produce, consume)
                    details.update(attempts=rows)
                    require(candidate is not None, f"H1 {label} unresolved: {rows}")
                    return candidate, rows

            human, original = run("authored", "ProofExport", ("original",))
            scripted, trials = run("scripted", "H1Export", ("substitute", "choice", "assemble"))
            require(human == baseline and scripted != human, "wrong H1 baseline or scripted proof")
            require([r["reason"] for r in original + trials] == ["checked", "kernel", "axiom", "checked"],
                    "H1 control did not reach the expected boundary")
        for name, packet in (("h5.authored.offline", human), ("h1.offline", scripted)):
            with phase(name, policy=goal.policy, packet=sha256(packet).hexdigest(),
                       proof_bytes=len(packet)) as observation:
                require(not draft.exists() and check(packet, SECONDS) == "checked", "H1 offline replay failed")
                observation.update(reason="checked")
        from tools import h3, h4
        h3.exercise(compiler, source, work, baseline, run_rust)
        h4.exercise(compiler, source, work, human, scripted)


def validate(observed):
    require({"h1.authored", "h1.scripted", "h1.offline"} <= observed.keys(), "missing H1 replay")
    human, scripted, offline = (observed["h1." + key] for key in ("authored", "scripted", "offline"))
    require(human["policy"] == scripted["policy"] == offline["policy"]
            and [r["reason"] for r in human["attempts"]] == ["checked"]
            and [r["reason"] for r in scripted["attempts"]] == ["kernel", "axiom", "checked"]
            and human["attempts"][0]["packet"] == observed["m0.cold"]["packet"]
            and scripted["attempts"][-1]["packet"] == offline["packet"] != observed["m0.cold"]["packet"],
            "H1 scope changed")
