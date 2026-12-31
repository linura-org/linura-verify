"""Disposable Q12/Q14 comparison. No result or trust choice reaches admission."""

import json

from tools import incremental, native, replay, storage, trust, trust_paths
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

MODULE = "TrustRangeReplay.lean"
ROOTS = native.ENTRIES
# One client replaces an assumed range with a checked consequence of the
# model proof. Its sibling must still react to the same named range.
STEPS = (
    # name, credit derives, upper bound, revoke, recheck, refused
    ("initial", False, 256, None, ROOTS, ()),
    ("discharge", True, 256, None, ("credit",), ()),
    ("weaken", True, 257, None, ("remaining",), ()),
    ("restore", True, 256, None, ("remaining",), ()),
    ("withdraw", True, 256, "range", (), ("remaining",)),
    ("recover", True, 256, None, ROOTS, ()),
    ("shared", True, 256, "kernel", (), ROOTS),
)


def dependencies(checker, packet, derive, limit, revoked):
    def premise(key, meaning):
        state = "open" if key == "range" and limit != 256 else "assumed"
        return trust_paths.fact(meaning, "revoked" if key == revoked else state)

    require(set(derive) <= set(ROOTS), "unknown range client")
    graph = {"kernel": premise("kernel", checker), "packet": trust_paths.fact(packet, "recorded")}
    if set(derive) != set(ROOTS):
        graph["range"] = premise("range", dict(domain="byte pairs", result_lt=limit))
    for entry in ROOTS:
        model = "claims/" + entry
        graph[model] = trust_paths.fact("M0.Claims/" + entry, "discharged",
                                        (("checker", "kernel"), ("term", "packet")))
        bound = "range"
        if entry in derive:
            bound = "derived/" + entry
            graph[bound] = trust_paths.fact("TrustRange.Fits/" + entry, "discharged", (("result", model),))
        graph[entry] = trust_paths.fact(dict(spec="Fixtures." + entry, result_lt=256), "required",
                                        (("model", model), ("bound", bound)))
    return graph


def verify_rows(rows, selected, derive):
    require(type(rows) is list and len(rows) == len(selected) > 0, "missing trust replay")
    for entry, row in zip(selected, rows, strict=True):
        require(type(row) is dict and set(row) == {"entry", "spec", "root", "axioms", "boundAxioms"}
                and row["entry"] == entry and row["root"] == "Replay." + entry
                and row["spec"] == "Fixtures." + entry and replay.allowed_axioms(row["axioms"])
                and (replay.allowed_axioms(row["boundAxioms"]) if entry in derive else row["boundAxioms"] is None),
                "wrong range discharge")
    return {row["entry"]: canonical(row) for row in rows}


def compare(checker, packet, run):
    trial = incremental.Trial()
    previous, steps = None, {}
    for name, discharge, limit, revoke, recheck, refused in STEPS:
        derive = ("credit",) if discharge else ()
        graph = dependencies(checker, packet, derive, limit, revoke)
        paths = trust_paths.describe(graph, ROOTS)
        affected = set(ROOTS)
        if previous is not None:
            delta = trust_paths.compare(previous, paths)
            affected = set(delta["before"]) | set(delta["after"])
        calls = []

        def observe(pending, rows):
            selected = tuple(k for k in ROOTS if k in pending)
            calls.append(selected)
            if selected:
                required = tuple(k for k in selected if k in derive)
                checked = verify_rows(run(selected, required), selected, required)
                # Reuse the complete observation, including its original reasons.
                # Rebuilding only the explanation could mask stale selective work.
                for k, proof in checked.items():
                    uses = paths["uses"][k]
                    facts = {use["fact"]: paths["facts"][use["fact"]] for use in uses}
                    rows[k] = canonical(dict(proof=json.loads(proof), facts=facts,
                                             uses=uses, reasons=reasons[k]))
            return rows, canonical({k: json.loads(v) for k, v in rows.items()})

        # A separate forward traversal sees all uses, even for denied requests
        # where neither path is allowed to invoke a proof worker.
        reasons = {k: sorted({paths["facts"][use["fact"]]["state"] for use in uses} & {"revoked", "open"})
                   for k, uses in paths["uses"].items()}
        denied = {k for k, flags in reasons.items() if "revoked" in flags}
        work = trial.compare(graph, frozenset(ROOTS), observe, revoked={revoke} if revoke else set())
        require(denied == set(refused) and work["refused"] == list(refused) and work["rechecked"] == list(recheck)
                and affected == set(refused or recheck), "wrong trust dependents")
        if refused:
            require(not calls and work["reason"] == "REVOKED" and trial.index is None,
                    "denied trust path reached replay")
            previous = None
        else:
            require(calls == [recheck, ROOTS] and set(work["reused"]) == set(ROOTS) - set(recheck),
                    "wrong selective trust work")
            previous = paths
        require([k for k, flags in reasons.items() if "open" in flags] ==
                (["remaining"] if name == "weaken" else []), "weakened range closed a requirement")
        steps[name] = dict(work=work, reasons=reasons)
    check_restore(steps)
    return steps


def check_restore(steps):
    require(len({steps[k]["work"]["observation"] for k in ("discharge", "restore", "recover")}) == 1
            and len({steps[k]["work"]["observation"] for k in ("initial", "discharge", "weaken")}) == 3,
            "restored trust differs from clean replay")


def exercise(work, packet, checker, checked):
    source = native.ROOT / "lean" / MODULE
    data = storage.read_regular(source, 65536, "trust path test")
    path = work / MODULE
    with path.open("xb") as stream:
        stream.write(data)
    scope = replay.identity({MODULE: data, "M0": checker.encode("ascii"),
                             "driver": (native.ROOT / "tools/trust_path_checks.py").read_bytes(),
                             "paths": (native.ROOT / "tools/trust_paths.py").read_bytes(),
                             "selector": (native.ROOT / "tools/incremental.py").read_bytes()})

    def run(selected, derive):
        (work / "selection.json").write_bytes(canonical(dict(selected=selected, derive=derive)))
        checked("TrustRangeReplay")
        return replay.read_inventory(work)

    digest = trust.digest(packet)
    with phase("q14.trust_paths", checker=scope, packet=digest) as details:
        steps = compare(scope, digest, run)
        details.update(steps=steps)
    require(path.read_bytes() == storage.read_regular(source, 65536, "trust path test") == data,
            "changed trust path test")
    print("Q14 trust paths " + canonical(steps).decode("ascii").rstrip(), flush=True)


def validate(observed):
    row = observed.get("q14.trust_paths")
    require(type(row) is dict and set(row) == {"checker", "packet", "steps"}
            and trust.identity(row["checker"]) and trust.identity(row["packet"])
            and row["packet"] == observed["m0.cold"]["packet"]
            and type(row["steps"]) is dict and set(row["steps"]) == {step[0] for step in STEPS},
            "incomplete trust comparison")
    for name, _, _, _, rechecked, refused in STEPS:
        entry = row["steps"][name]
        reasons = {k: ["revoked"] if k in refused else ["open"] if name == "weaken" and k == "remaining" else []
                   for k in ROOTS}
        require(type(entry) is dict and set(entry) == {"work", "reasons"} and entry["reasons"] == reasons
                and type(entry["work"]) is dict, "missing trust path reasons")
        work = entry["work"]
        expected = dict(rechecked=list(rechecked), refused=list(refused),
                        reused=[] if refused else sorted(set(ROOTS) - set(rechecked)))
        if refused:
            expected.update(reason="REVOKED")
        else:
            require(trust.identity(work.get("observation")), "missing trust path observation")
            expected.update(observation=work["observation"])
        require(comparable(expected) == comparable(work), "incomplete trust path work")
    check_restore(row["steps"])
