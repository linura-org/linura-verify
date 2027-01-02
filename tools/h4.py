"""H4 differential maintenance on the producer-free H3 repair history."""

import re
import subprocess
from time import monotonic

from tools import h1, h3, impact, incremental, native, replay, trust
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import ROOT, require

PHASE = "h4.maintenance"
ROOTS = ("model", "repair")
# Case, H3 proposal, H1 packet position, expected selective calls.
CASES = (
    ("overflow", 2, 0, ROOTS),
    ("underflow", 0, 0, ("repair",)),
    ("repaired", 1, 0, ("repair",)),
    ("unchanged", 1, 0, ()),
    ("replacement", 1, 1, ROOTS),
    ("rename", 1, 1, ("repair",)),
    ("restored", 1, 1, ROOTS),
    ("revoked", 1, 1, ()),
    ("reinstated", 1, 1, ROOTS),
    ("lost-index", 1, 1, ROOTS),
    ("interrupted", 1, 0, ("model",)),
    ("restart", 1, 0, ROOTS),
)


def checker():
    paths = ("tools/h4.py", "lean/CheckPacket.lean", "lean/H3Export.lean")
    inputs = {path: (ROOT / path).read_bytes() for path in paths}
    return replay.identity({**inputs, **impact.sources(), "guard": h3.checker().encode()})


def graph(policy, packet, raw, hint):
    fact = incremental.Fact
    return {
        "policy": fact(policy.encode()),
        "packet": fact(packet),
        "model": fact(b"M0", (("checker", "policy"), ("proof", "packet"))),
        "source": fact(raw),
        "hint": fact(hint),
        "repair": fact(b"H3", (("caller", "model"), ("binding", "source"), ("proposal", "hint"))),
    }


def observation(rows):
    return canonical([rows[root].decode("ascii") for root in ROOTS])


def campaign(pins, policy, *, packets=None, consume=None):
    """Reconstruct expected scope without workers, or compare actual calls and all decisions to it."""
    require(len(pins) == 2 and all(trust.identity(p) for p in pins) and pins[0] != pins[1]
            and (packets is None) == (consume is None), "invalid H4 proof history")
    if packets is not None:
        require(tuple(map(h3.digest, packets)) == pins, "changed H4 packet")
    trial = incremental.Trial()
    history, claims, prior = [], [], {}
    for case, code, index, selected in CASES:
        pin = pins[index]
        # The actual selector sees the complete packet. A tagged prefix keeps
        # Impact's joint interning stable for I1 reconstruction from distinct pins.
        packet = b"proof:" + pin.encode() + (packets[index] if packets else b"")
        raw = h3.candidate(ROOT, code)
        if case == "rename":
            require(raw.count(b"room") == 2, "wrong H4 binding")
            raw = raw.replace(b"room", b"left")
        hint = canonical([code, 0, 255])
        current = graph(policy, packet, raw, hint)
        if case == "lost-index":
            trial.index, prior = None, {}
        revoked = ("policy",) if case == "revoked" else ()
        calls = [list(selected), list(ROOTS)]
        expected = dict(rechecked=list(selected), reused=sorted(set(ROOTS) - set(selected)), refused=[])
        if revoked:
            calls = []
            expected.update(reused=[], refused=list(ROOTS), reason="REVOKED")
        elif case == "interrupted":
            calls = [["model"]]
            expected = dict(reason="INTERRUPTED")
        elif case == "rename":
            expected.update(refused=["repair"], reason="BINDING")
        else:
            outcome = observation(dict(model=canonical(pin), repair=canonical(h3.record(code, raw))))
            expected["observation"] = h3.digest(outcome)

        if consume is not None:
            result, actual = compare(trial, current, revoked, case, consume, packets[index], raw, hint)
            require(actual == calls and result == expected, f"H4 replay changed for {case}")
        row = dict(case=case, packet=pin, source=h3.digest(raw), hint=h3.digest(hint), calls=calls, **expected)
        if case != "interrupted":
            affected = expected["refused" if revoked else "rechecked"]
            claim = impact.claim(prior, current, set(ROOTS), revoked, affected)
            row["impact"] = impact.digest(claim)
            claims.append(claim)
        history.append(row)
        prior = {} if "reason" in expected else current
    controls = [dict(c, selected=sorted(set(c["selected"]) ^ {root})) for c in claims for root in c["roots"]]
    return dict(checker=policy, history=history, controls=impact.digest(controls)), claims, controls


class Interrupted(Exception):
    """A deliberate stop immediately after one fresh M0 check."""


def compare(trial, current, revoked, case, consume, packet, raw, hint):
    calls = []

    def evaluate(selected, prior):
        calls.append([])
        rows = prior.copy()
        for root in selected:
            calls[-1].append(root)
            value = consume(root, packet, raw, hint)
            if case == "interrupted" and root == "model":
                raise Interrupted
            rows[root] = canonical(value)
        return rows, observation(rows)

    try:
        result = trial.compare(current, set(ROOTS), evaluate, revoked=revoked)
    except Interrupted:
        require(case == "interrupted" and trial.index is None, "lost H4 interruption")
        return dict(reason="INTERRUPTED"), calls
    return result, calls


def exercise(compiler, source, work, human, scripted):
    _, _, isolated, _ = native.lean_tools(compiler, source, work)
    goal = h1.Request(native.model_policy(ROOT, ROOT / "lean"))
    snapshot = {work / f"{m}.lean": (ROOT / f"lean/{m}.lean").read_bytes()
                for m in (*h3.IMPORTS, "CheckPacket")}
    for m in (*native.MODEL_MODULES, "ProofReplay", *h3.MODULES):
        path = work / f"{m}.olean"
        snapshot[path] = path.read_bytes()
    policy = checker()
    inputs = impact.sources()

    def check_inputs():
        require(all(p.read_bytes() == value for p, value in snapshot.items()) and checker() == policy,
                "changed H4 consumer")

    def consume(root, packet, raw, hint):
        check_inputs()
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("H4 replay deadline")
        if root == "model":
            require(h1.replay_one(work, isolated, goal, packet, remaining) == "checked", "H4 model rejected")
            return h3.digest(packet)
        path = work / "proofs.json"
        path.write_bytes(packet)
        try:
            return h3.verify(work, isolated, {path: packet}, hint, raw, remaining)
        except subprocess.CalledProcessError as exc:
            reject_binding(exc, work, raw, hint, packet)

    with phase(PHASE) as details:
        deadline = monotonic() + h1.SECONDS
        packets = (human, scripted)
        pins = tuple(map(h3.digest, packets))
        report, claims, controls = campaign(pins, policy, packets=packets, consume=consume)
        check_inputs()
        require(monotonic() <= deadline, "H4 replay exceeded deadline")
        impact.check(compiler, work.parent, inputs, claims, controls, [], [])
        details.update(report)
        validate_trace(details, pins)


def reject_binding(exc, work, raw, hint, packet):
    # Python 3.14 emits a ctypes warning before executing the isolated Lean process.
    output = exc.output or b""
    prefix = str(ROOT / "tools/isolate.py").encode() + b":"
    if output.startswith(prefix):
        warning, _, output = output.partition(b"\n")
        require(re.fullmatch(rb"[0-9]+: DeprecationWarning: Due to '_pack_', the 'Rule' Structure [^\r\n]+",
                             warning[len(prefix):]) and output.startswith(b"  class Rule(c.Structure):\n"),
                "unexpected H4 worker output")
        output = output.removeprefix(b"  class Rule(c.Structure):\n")
    require(raw == h3.candidate(ROOT, 1).replace(b"room", b"left") and h3.parse(hint) == 1
            and exc.returncode == 1
            and re.fullmatch(rb"(?:H3Replay\.lean:[0-9]+:[0-9]+: )?error: kernel rejected proof\n?",
                             output)
            and (work / "candidate.rs").read_bytes() == raw and (work / "hint.json").read_bytes() == hint
            and (work / "proofs.json").read_bytes() == packet
            and all((work / name).read_bytes() == b"" for name in ("checked.json", "inventory.json")),
            "unexpected H4 rejection")
    raise incremental.Refusal("repair", "BINDING") from exc


def validate_trace(details, pins):
    expected, _, _ = campaign(pins, checker())
    require(canonical(details) == canonical(expected), "changed H4 scope")


def validate(observed):
    require(PHASE in observed, "missing H4 replay")
    h3.validate(observed)
    h1.validate(observed)
    validate_trace(observed[PHASE], (observed[h3.PHASE]["packet"], observed["h1.offline"]["packet"]))
