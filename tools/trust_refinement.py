"""J15. Exercise a checked replacement for replay.summarize. No admission interface."""

from hashlib import sha256
from itertools import product
import json

from tools import a1, incremental, native, replay, storage
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.incremental import Fact
from tools.repository import require

PROFILE = "J15/priority/v1"
KEYS = (("cpu", "B"), ("gpu", "B"), ("foreign", "B"))
FLAGS = ("open", "unsupported", "invalid")
VERDICTS = ("INVALID", "REFUTED", "UNSUPPORTED", "INCONCLUSIVE", "ACCEPTED")
MODULES = (*native.MODEL_MODULES, "ProofReplay", "Admission", "DispositionTable")
WORKER = "DispositionReplay"
FILES = (*native.DRIVER_INPUTS, "tools/a1.py", "tools/incremental.py", "tools/trust_refinement.py",
         "tools/evidence.py", *(f"lean/{name}.lean" for name in (*MODULES, WORKER)))
PHASES = ("j15.original", "j15.replay", "j15.controls")


def digest(value):
    return sha256(canonical(value)).hexdigest()


def sources():
    files = {path: storage.read_regular(native.ROOT / path, native.MAX_PACKET, path) for path in FILES}
    require(all(0 < len(data) <= native.MAX_PACKET for data in files.values()), "invalid J15 input size")
    return files


def domain():
    # One claim across two targets. The third key can occur only in evidence.
    return list(product(range(4), range(8), range(8), range(8)))


def original():
    """Always invoke the implementation used by evidence.derive_decision."""
    def select(mask, labels):
        return {key for i, key in enumerate(labels) if mask & (1 << i)}

    return [VERDICTS.index(replay.summarize(select(required, KEYS), select(proved, KEYS),
                                            select(refuted, KEYS), select(flags, FLAGS)))
            for required, proved, refuted, flags in domain()]


def propose():
    """Untrusted producer. Digit order is valid, refuted, unsupported, complete."""
    rows = (("INVALID" if not valid else "REFUTED" if refuted else "UNSUPPORTED" if unsupported
             else "ACCEPTED" if complete else "INCONCLUSIVE")
            for valid, refuted, unsupported, complete in product((False, True), repeat=4))
    return sum(5**i * VERDICTS.index(label) for i, label in enumerate(rows))


def certificate(scope, table):
    # Closed Eq.refl Nat table. The worker needs reference = table, so the kernel
    # must independently reduce J1 priority for all sixteen inputs.
    term = [{"const": {"levels": [1], "name": "Eq.refl"}}, {"const": {"levels": [], "name": "Nat"}},
            {"app": {"fn": 0, "arg": 1}}, {"nat": {"value": table}}, {"app": {"fn": 2, "arg": 3}}]
    return canonical(dict(scope=scope, table=table, term=term)).rstrip(b"\n")


def inventories(files, table):
    """The consumer fixes both clients, their common premises and the permitted change."""
    checker = replay.identity(files)
    request = dict(profile=PROFILE, checker=checker, keys=KEYS, flags=FLAGS, verdicts=VERDICTS,
                   domain=digest(domain()), target=native.HOST, toolchain=native.lean_pin()[:2])
    facts = {
        "host": Fact(canonical(request)),
        "decoder": Fact(files["lean/ProofReplay.lean"], (("runtime", "host"),)),
        "kernel": Fact(canonical(native.lean_pin()[:2]), (("runtime", "host"),)),
        "model": Fact(files["lean/Admission.lean"], (("kernel", "kernel"),)),
        "python": Fact(files["tools/replay.py"], (("runtime", "host"),)),
        "priority": Fact(b"replay.summarize", (("rule", "python"),)),
        "decision": Fact(canonical(request), (("step", "priority"), ("specification", "model"),
                                             ("decoder", "decoder"))),
        "retained": Fact(b"foreign target control", (("step", "python"),)),
    }
    replacement = Fact(canonical(dict(table=table, checker=checker)),
                       (("rule", "model"), ("proof", "kernel"), ("transport", "decoder")))
    return facts, dict(facts, priority=replacement)


def inventory_id(graph):
    return digest({name: [sha256(fact.value).hexdigest(), fact.edges] for name, fact in graph.items()})


def impact(before, after):
    """Compare both indexes. No new trusted premise, changed client or removed edge."""
    _, old = incremental.dependencies(before)
    _, new = incremental.dependencies(after)
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    require(before.keys() == after.keys() and changed == {"priority"} and after["priority"].edges ==
            (("rule", "model"), ("proof", "kernel"), ("transport", "decoder")),
            "unapproved trust change")
    affected = incremental.closure(changed, old, new)
    return dict(before=inventory_id(before), after=inventory_id(after),
                affected=sorted(affected), shared=sorted(before.keys() - affected),
                python_before=sorted(incremental.closure({"python"}, old) & {"decision", "retained"}),
                python_after=sorted(incremental.closure({"python"}, new) & {"decision", "retained"}))


def policy(files, table):
    """Pin the selected artifact as data. Replay needs no producer invocation."""
    require(type(table) is int and 0 <= table < 5**16, "invalid J15 table")
    before, after = inventories(files, table)
    change = impact(before, after)
    scope = digest(dict(profile=PROFILE, **change))
    return dict(**change, scope=scope, checker=replay.identity(files), table=table, cases=len(domain()))


def measurement(files):
    plan = policy(files, propose())
    proof = certificate(plan["scope"], plan["table"])
    return dict(plan, proof=sha256(proof).hexdigest(), expected=digest(original()))


def compare_outputs(outputs):
    """Compare ordered verdict codes. Reject even Python's bool/int aliases."""
    expected = original()
    require(type(outputs) is list and len(outputs) == len(expected), "incomplete J15 observation")
    for args, x, y in zip(domain(), expected, outputs, strict=True):
        require(type(y) is int and y == x, f"J15 disagreement at {args}: expected {x}, got {y!r}")


def audit(report, scope, table):
    require(type(report) is dict and set(report) == {"scope", "table", "outputs", "axioms"}
            and report["scope"] == scope and type(report["table"]) is int and report["table"] == table
            and replay.allowed_axioms(report["axioms"]), "unbound J15 report")
    compare_outputs(report["outputs"])


def check(work, isolated, table, proof):
    """Check a fresh proof or explicitly withhold this diagnostic. Never use a saved report."""
    details = policy(sources(), table)
    path = work / "scope"
    scope = details["scope"]
    path.write_text(scope, encoding="ascii")
    if proof is None:
        a1.replay_packet(work, isolated, WORKER + ".lean", b"", "missing disposition proof")
        return "INCONCLUSIVE"
    require(type(proof) is bytes and 0 < len(proof) <= 4096, "bad J15 proof size")
    report = a1.replay_packet(work, isolated, WORKER + ".lean", proof)
    require(path.read_bytes() == scope.encode("ascii"), "changed J15 scope")
    audit(report, scope, details["table"])
    return "BOUNDED_EQUIVALENCE"


def controls(work, isolated, details):
    scope, table = details["scope"], details["table"]
    require(check(work, isolated, table, None) == "INCONCLUSIVE", "missing proof used a fallback")
    stale = certificate(digest("different subject"), table)
    # A stale term for a substituted table, then a fresh term for the same wrong rule.
    changed = table + 1
    packet = dict(json.loads(certificate(scope, table)), table=changed)
    forged = dict(json.loads(certificate(scope, table)), verifier=digest("self-asserted"), outputs=[])
    for data, reason in ((stale, "stale disposition proof"),
                         (canonical(forged).rstrip(b"\n"), "invalid disposition encoding"),
                         (canonical(packet).rstrip(b"\n"), "disposition: kernel rejected proof")):
        a1.replay_packet(work, isolated, WORKER + ".lean", data, reason)
    changed_scope = policy(sources(), changed)["scope"]
    require(changed_scope != scope, "J15 table not bound")
    (work / "scope").write_text(changed_scope, encoding="ascii")
    a1.replay_packet(work, isolated, WORKER + ".lean", certificate(changed_scope, changed),
                     "disposition: kernel rejected proof")


def validate(observed):
    expected = measurement(sources())
    require(all(comparable(observed.get(name)) == comparable(expected) for name in PHASES),
            "missing or changed J15 measurement")


def exercise(compiler, root, work):
    work.mkdir()
    stage, build, isolated, _ = native.lean_tools(compiler, root / "lean", work)
    with phase(PHASES[0]) as details:
        files = sources()
        details.update(measurement(files))
        require(details["python_before"] == ["decision", "retained"] and details["python_after"] == ["retained"]
                and details["affected"] == ["decision", "priority"], "wrong J15 impact")
        require(replay.summarize({KEYS[2]}, {KEYS[2]}, set(), set()) == "ACCEPTED", "retained client drift")
    with phase(PHASES[1], **details):
        for name in MODULES:
            build(name)
        stage(WORKER)
        proof = certificate(details["scope"], details["table"])
        require(check(work, isolated, details["table"], proof) == "BOUNDED_EQUIVALENCE", "unproved J15 table")
    with phase(PHASES[2], **details):
        controls(work, isolated, details)
    require(files == sources() and all((work / f"{m}.lean").read_bytes() == files[f"lean/{m}.lean"]
                                       for m in (*MODULES, WORKER)), "J15 checker drift")
    print("J15 disposition refinement " + json.dumps(details, sort_keys=True), flush=True)
