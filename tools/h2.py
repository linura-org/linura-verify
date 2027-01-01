"""H2. Search for A7 certificates through a restricted script and a fresh kernel per attempt."""

from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic

from tools import a1, a7, h1, native, replay
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

IMPORTS = (*native.MODEL_MODULES, "ProofReplay", "A5Scalar", "F3", "A5", "A6", "A7", "A7Cases")
DRIVERS = (*native.DRIVER_INPUTS, "tools/a1.py", "tools/a2.py", "tools/a7.py", "tools/h1.py", "tools/h2.py",
           "tools/evidence.py")
PROVIDERS = {"original": 6, "revised": 2}
SEED = canonical([6, 6])
RETRIES = ("preservation", "descent")


def parse(packet):
    require(type(packet) is bytes and 0 < len(packet) <= len(b"[255,255]\n"), "bad H2 size")
    hint = json.loads(packet.decode("ascii"))
    require(type(hint) is list and len(hint) == 2 and all(type(x) is int and 0 < x <= 255 for x in hint)
            and canonical(hint) == packet, "invalid H2 hint")
    return hint


def audit(provider, packet, report):
    """Independently predict the first failed obligation. This never supplies a certificate."""
    stride, divisor = parse(packet)
    step = PROVIDERS[provider]
    failure = a7.violation(lambda x: x <= 240 and x % 6 == 0,
                           lambda x: x <= 240 and x % stride == 0, lambda x: x == 240,
                           lambda x: (240 - x) // divisor, lambda x: x + step if x < 240 else None)
    reason, witness = failure or ("checked", None)
    require(type(report) is dict and replay.allowed_axioms(report.get("axioms"))
            and canonical(report) == canonical(dict(provider="H2." + provider, hint=[stride, divisor],
                                                   failed=witness, axioms=report["axioms"])),
            "H2 replay disagreement")
    return reason, witness


def repair(goal, seed, propose, check, confirm, *, clock=monotonic):
    """Use only the last checked hint and witness. No restart between lemma and rank search."""
    require(goal == request(goal.policy, "revised"), "wrong H2 provider")
    require(callable(confirm), "missing H2 offline replay")
    hint = parse(seed)
    transitions = []

    def worker(attempt, timeout):
        require(attempt.request == goal, "changed H2 goal")
        return propose(canonical(hint), timeout)

    def verify(packet, timeout):
        nonlocal hint
        stride, divisor = parse(packet)
        reason, x = check(packet, timeout)
        if reason in RETRIES:
            y = x + PROVIDERS["revised"]
            hint = [stride, divisor, x, y]
            transitions.append([x, y])
        return reason

    packet, attempts = h1.search(goal, worker, verify, clock=clock, retry_on=RETRIES, confirm=confirm)
    return packet, attempts, transitions


def checker_inputs():
    modules = [f"lean/{name}.lean" for name in (*IMPORTS, "H2", "H2Replay")]
    return {key: (native.ROOT / key).read_bytes() for key in (*DRIVERS, *modules)}


def request(checker, provider):
    require(provider in PROVIDERS, "unknown H2 provider")
    return h1.Request(checker, (("H2.certified", "H2." + provider),))


def check_hint(work, isolated, entry, snapshot, checker, goal, provider, packet, timeout):
    require(goal == request(checker, provider) and (work / "provider").read_text("ascii") == provider
            and all(p.read_bytes() == data for p, data in snapshot.items()), "changed H2 request")
    report = a1.replay_packet(work, lambda name: isolated(name, timeout=timeout), entry, packet)
    return audit(provider, packet, report)


def propose_hint(draft, isolated, module, feedback, timeout):
    (draft / "hint.json").write_bytes(feedback)
    path = draft / "proofs.json"
    path.write_bytes(b"")
    isolated(module, timeout=timeout)
    return native.read_packet(path, completed=True)


def exercise(compiler, source, built):
    # Reuse the A7 build, but never a prior replay output or producer declaration.
    with TemporaryDirectory(dir=built.parent) as tmp:
        work = Path(tmp)
        stage, build, isolated, _ = native.lean_tools(compiler, source, work)
        inputs = checker_inputs()
        for module in IMPORTS:
            require((built / f"{module}.lean").read_bytes() == inputs[f"lean/{module}.lean"],
                    "stale H2 dependency")
            shutil.copyfile(built / f"{module}.olean", work / f"{module}.olean")
        build("H2")
        entry = stage("H2Replay")
        for module in ("H2", "H2Replay"):
            require((work / f"{module}.lean").read_bytes() == inputs[f"lean/{module}.lean"], "stale H2 checker")
        checker = replay.identity(inputs)
        snapshot = {p: p.read_bytes() for p in work.iterdir()}
        selector = work / "provider"

        def check(goal, provider, packet, timeout):
            return check_hint(work, isolated, entry, snapshot, checker, goal, provider, packet, timeout)

        selector.write_text("original", encoding="ascii")
        before = request(checker, "original")
        with phase("h2.original", checker=checker, packet=sha256(SEED).hexdigest()):
            require(check(before, "original", SEED, h1.SECONDS) == ("checked", None), "unproved H2 baseline")

        selector.write_text("revised", encoding="ascii")
        goal = request(checker, "revised")

        def verify(packet, timeout):
            return check(goal, "revised", packet, timeout)

        with phase("h2.controls", checker=checker):
            for packet, expected in ((b"[6,6,240]\n", "wrong H2 hint count"),
                                     (b"[0,6]\n", "bad H2 hint range"),
                                     (b"[6, 6]\n", "noncanonical H2 packet")):
                a1.replay_packet(work, isolated, entry, packet, expected)
            require(verify(canonical([1, 1]), h1.SECONDS) == ("preservation", 239), "unexpected H2 control")

        with ExitStack() as producer_work:
            draft = Path(producer_work.enter_context(TemporaryDirectory(dir=built.parent)))
            stage_proof, _, isolated_proof, _ = native.lean_tools(compiler, source, draft)
            module = stage_proof("H2Export")
            script = (draft / module).read_bytes()
            require(script == (native.ROOT / "lean" / module).read_bytes(), "stale H2 producer")
            producer = sha256(script).hexdigest()

            def propose(feedback, timeout):
                return propose_hint(draft, isolated_proof, module, feedback, timeout)

            def confirm(packet, timeout):
                producer_work.close()
                with phase("h2.offline", checker=checker, packet=sha256(packet).hexdigest()):
                    require(not draft.exists() and verify(packet, timeout) == ("checked", None),
                            "H2 producer-free replay failed")
                    return "checked"

            with phase("h2.repair", checker=checker, producer=producer) as details:
                packet, attempts, transitions = repair(goal, SEED, propose, verify, confirm)
                details.update(attempts=attempts, transitions=transitions)
                require(packet is not None, f"H2 unresolved: {attempts}")
                validate_trace(details)
        require(inputs == checker_inputs(), "H2 policy changed")
        print(f"H2 repaired the A7 certificate in {len(attempts)} attempts. Witnesses {transitions}.", flush=True)


def validate_trace(details):
    """Record the exact diagnostic path, including the two refuted certificates."""
    expected = []
    for i, (hint, reason) in enumerate(zip(([6, 6], [2, 6], [2, 2]), (*RETRIES, "checked"), strict=True)):
        packet = canonical(hint)
        expected.append(dict(number=i + 1, parent=i or None, proof_bytes=len(packet),
                             packet=sha256(packet).hexdigest(), reason=reason))
    require(comparable(details.get("attempts")) == comparable(expected)
            and comparable(details.get("transitions")) == comparable([[0, 2], [2, 4]]), "wrong H2 trace")


def validate(observed):
    phases = ("h2.original", "h2.controls", "h2.repair", "h2.offline")
    require(all(type(observed.get(name)) is dict for name in phases), "missing H2 phases")
    original, _, repaired, offline = (observed[name] for name in phases)
    validate_trace(repaired)
    checker = replay.identity(checker_inputs())
    require(all(observed[name].get("checker") == checker for name in phases)
            and repaired.get("producer") == sha256((native.ROOT / "lean/H2Export.lean").read_bytes()).hexdigest()
            and repaired["attempts"][0]["packet"] == original.get("packet")
            and repaired["attempts"][-1]["packet"] == offline.get("packet"), "wrong H2 scope")
