"""Offline R0 statement construction comparisons. Never consumed by replay."""

from hashlib import sha256

from tools import evidence, identity_checks, object_checks, r0, reference_checks, source_decision
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import read_json, require


def typed(formula):
    witnesses = formula["witnesses"]
    return dict(positive=witnesses["then"], negative=witnesses["else"], samples=formula["cases"])


def probes(suite, selections):
    """Reuse J11's independent comparison, then check the actual contract in the snapshot."""
    for name, trial, verdict in selections:
        if not (name.startswith("flat-projection-") or name == "flat-model"):
            continue
        index = trial["readId"]
        read = suite["reads"][index]
        req = suite["requests"][suite["closures"][read["closureId"]]["requestId"]]
        request = evidence.decode(bytes(suite["blobs"][req["rawId"]]))
        formula = object_checks.formula(request["entry"])
        snapshot = [suite["objects"][i] for i in read["sources"] if i is not None]
        bound = any(x["ref"] == req["intent"]["contract"] and bytes(x["raw"]) == canonical(formula)
                    for x in snapshot)
        result = verdict["reference"] if bound and request["profile"] == "R0" else None
        yield name, dict(readId=index, formula=typed(formula)), dict(reference=result)


def plans(root):
    """Exercise the real planner on the reviewed files with simulated build and trust identities."""
    from tools import native

    contract = read_json(root / "contracts/arithmetic-v1.json", integer_only=True)
    models = r0.checked_models(contract, native.ENTRIES)
    mappings = {name: r0.check_source((root / "crates" / native.PACKAGE / "src" / f"{name}.rs").read_bytes(),
                                       name, models[name]) for name in native.ENTRIES}
    build = dict(rust="J12 comparison", flags=r0.compiler_flags(native.HOST), mappings=mappings)
    return source_decision.plan(root, build, sha256(b"J12 subject").hexdigest(),
                                sha256(b"J12 checker").hexdigest(), native.HOST, native.ENTRIES)


def variants(formula):
    """Vary the typed contract without trusting a list of expected acceptances."""
    cases = [[i, 0, 255 - i] for i in range(17)]
    for count in (0, 1, 16, 17):
        yield f"size-{count}", dict(formula, cases=cases[:count])
    for name, changed in (("order", cases[1::-1]), ("duplicate", [[1, 0, 2], [1, 0, 3]]),
                          ("width", [[1, 2]]), ("overflow", [[0, 255, 256]])):
        yield name, dict(formula, cases=changed)
    for branch in ("then", "else"):
        witnesses = formula["witnesses"]
        for name, changed in (("valid", [255, 0, 99]), ("short", []), ("overflow", [256, 0, 0])):
            yield f"{branch}-{name}", dict(formula, witnesses=witnesses | {branch: changed})


def examples(planned, request_intent):
    for entry, plan in planned.items():
        def trial(request, formula):
            raw = canonical(request)
            answer = identity_checks.answer("request", raw)
            return dict(intent=request_intent(request), formula=typed(formula),
                        frame=answer["header"] + list(raw), digest=answer["digest"])

        def expected(formula, statements):
            return dict(projection=dict(contract=list(canonical(formula)),
                                        statements=[list(canonical(obj)) for obj in statements]))

        request = plan["request"]
        fields = plan["statements"]["F"]
        formula = {k: fields[k] for k in ("cases", "profile", "spec", "witnesses")}
        require(source_decision.ref("contract", formula) == request["contract"], "wrong planner contract")
        original = trial(request, formula)
        yield entry, original, expected(formula, plan["statements"].values())
        yield f"{entry}-withheld", dict(original, digest=[]), dict(projection=None)
        model = {k: v for k, v in request.items() if k not in ("source", "mapping")}
        model["profile"] = "M0"
        yield f"{entry}-model", trial(evidence.decode(canonical(model)), formula), dict(projection=None)
        for label, changed in variants(formula):
            intent = dict(request, contract=source_decision.ref("contract", changed))
            try:
                source_decision.check_cases(changed["cases"])
                source_decision.check_witnesses(changed["witnesses"])
            except ValueError:
                result = dict(projection=None)
            else:
                ref = source_decision.ref("request", intent)
                rows = (source_decision.projection(entry, ref, row, changed) for row in evidence.obligations(intent))
                result = expected(changed, rows)
            yield f"{entry}-{label}", trial(intent, changed), result


def exercise(flags, env, work, run_tool, request_intent):
    from tools import native

    with phase("j12.projections") as measurement:
        root = work / "planner"
        native.copy_inputs(root, native.SOURCE_INPUTS)
        planned = plans(root)
        rows = list(examples(planned, request_intent))
        data = canonical([dict(caseId=i, **item) for i, (_, item, _) in enumerate(rows)])
        require(len(data) <= evidence.MAX_RECORD, "oversized projection corpus")
        (work / "projections.json").write_bytes(data)
        output = run_tool([*flags, "--run", "StatementConstructionTests.lean"], env=env, cwd=work,
                          limit=evidence.MAX_RECORD)
        require(output.endswith(b"\n"), "unterminated projection output")
        reference_checks.compare_fields(rows, output.splitlines(), stage="J12 projections")
        measurement.update(claims={k: list(v["statements"]) for k, v in planned.items()},
                           cases=len(rows), withheld=sum(result["projection"] is None for _, _, result in rows))
        print(f"J12 matched {len(rows)} planner and formula comparisons.", flush=True)
        return len(data)


def validate_measurement(observed):
    """A benchmark must cover both reviewed entries and include negative controls."""
    from tools import native

    data = observed.get("j12.projections", {})
    cases, withheld = data.get("cases"), data.get("withheld")
    require(data.get("claims") == {entry: list("BDEFST") for entry in native.ENTRIES}
            and type(cases) is int and type(withheld) is int
            and min(withheld, cases - withheld) >= len(native.ENTRIES), "incomplete J12 projections")
