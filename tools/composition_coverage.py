"""Six views of the exact restored A3/F2 claim, with the refuted image kept separate."""

from tools import a2, a3, f2, incremental, native, proof_coverage as coverage, replay, trust
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.repository import require

ENTRIES = (*a2.CALLERS, *a3.ROOTS)
BINDINGS = tuple((name, rev) for name in f2.PROVIDERS for rev in a2.REVISIONS)
PHASE = "j.coverage.a3"


def project(checker, calls, binding, credit, image, source, target, comparison):
    """Project only complete local replay outputs under consumer-held inputs."""
    provider, revision, data, proof = binding
    finish, term = credit
    require(type(finish) is bytes and finish == native.read_unit(
        native.ROOT / "crates" / native.PACKAGE / "src" / "credit.rs"), "changed credit source")
    require(type(term) is bytes and term and type(proof) is bytes and proof, "missing composition term")
    packet = b"[" + proof + b"," + term + b"]"
    require(0 < len(packet) <= native.MAX_PACKET and type(image) is bytes
            and image.startswith(f"F2/v1\nadjust {provider} {revision}\n".encode("ascii")),
            "invalid composition binding")
    require(type(target) is dict and target.get("packet") == trust.digest(packet)
            and target.get("image") == reference("artifact", image), "changed target binding")
    # Repeat the worker inventory checks and derive the counterexample summary again.
    target_row = {k: v for k, v in target.items() if k not in ("image", "packet")}
    fields = ("root", "localRoot", "provider", "revision", "localAxioms", "axioms", "witness")
    require(type(comparison) is dict and set(fields) <= comparison.keys(), "missing comparison fields")
    result = dict(source=source, target=target_row, integration={k: comparison[k] for k in fields})
    _, _, expected = a3.integration(result, provider, revision, image, a3.reroute(image))
    require(canonical(expected) == canonical(comparison), "changed composition observation")
    local, rows = coverage.callers(checker, calls, binding, source["calls"])
    top_data, top = a3.inventory(native.ROOT)
    graph = f2.bind(a3.dependencies(checker, calls, top, credit, provider, data, proof, revision), image)
    incremental.dependencies(graph)
    inputs = {k: canonical([v.value.hex(), v.edges]) for k, v in graph.items()}
    inputs["top_source"] = top_data
    context = dict(local.context, profile="A3/F2", packet=trust.digest(packet),
                   subject=replay.identity(inputs), artifact=target["image"],
                   comparison=trust.digest(canonical(comparison)),
                   authority="A3 and F2 reviewed assumptions (ADR 0016 and 0018)",
                   assumptions=dict(local.context["assumptions"],
                                    rendering="ordered F2 table and byte rendering",
                                    projection="consumer mapping of replay roots to coverage uses"))
    # Reuse A2 requirements, never findings or authorizations from a different scope.
    plan = coverage.Plan(context, ENTRIES, uses=local.uses, excluded=local.excluded)
    plan.excluded["correspondence"]["native instructions"] = "F2 ends at the structured stack target"
    plan.excluded["implementation"]["dynamic dispatch"] = "fixed acyclic direct-call table"
    checked = {}
    assumptions = tuple(context["assumptions"])

    def add(key, root, conclusion, requires, axioms, *, bridge=False):
        statement = trust.digest(canonical([context["subject"], key, root, conclusion, requires, assumptions]))
        plan.add(key, coverage.Goal(root, statement, conclusion, requires, assumptions, bridge))
        checked[key] = tuple(axioms)

    for name, goal in local.goals.items():
        add(name, goal.root, goal.conclusion, goal.requires, rows[name].axioms, bridge=goal.bridge)
    add("credit", "Replay.finish", "R0.Guarantee/Fixtures.credit", (), source["creditAxioms"], bridge=True)
    # Use the entire enclosing root audit for each intermediate obligation.
    add("refinement", "Replay.distance", "credit refines exactSum", ("credit",), source["axioms"], bridge=True)
    add("routes", "Replay.distance", "reachable sum fits and equals distance",
        a2.CALLERS, source["axioms"], bridge=True)
    add("distance", "Replay.distance", "A3.System/distance",
        ("routes", "refinement"), source["axioms"])
    add("image", "Replay.compiled", "F2.Certified/exactImage and allEntries",
        ("distance", "provider", *a2.CALLERS), target["axioms"], bridge=True)
    for slot, entry in zip((1, 2, 4), ENTRIES, strict=True):
        target_key = "F2/" + entry
        add(target_key, "Replay.compiled", f"F2.Behavior/{entry}/slot{slot}",
            ("image", entry), target["axioms"])
        plan.use("implementation", f"F2 slot {slot}", entry, target_key)
        plan.use("specification", "complete byte square on F2", entry, target_key)
        for outcome in ("progress", "no fault", "empty trace", "result=" + entry):
            plan.use("behavior", "F2/" + outcome, entry, target_key)
        plan.use("proof", target_key, entry, target_key)
        plan.use("proof", "compiled module", entry, "image")
        plan.use("correspondence", "exact image and ordered target", entry, "image", target_key)
        for assumption in assumptions:
            plan.use("trust", "F2/" + assumption, entry, "image", target_key)

    for name in ("provider", "adjust", *a2.CALLERS, "credit", "refinement", "routes", "distance"):
        plan.use("proof", name, "distance", name)
    for step in [expr for _, expr in top["bindings"]] + [top["result"]]:
        plan.use("implementation", f"{step[0]}({step[-2]},{step[-1]})", "distance", step[0], "distance")
    plan.use("specification", "exact sum on reachable pairs", "distance", "refinement", "routes")
    plan.use("correspondence", "credit to exact sum", "distance", "refinement")
    plan.use("correspondence", "external wiring", "distance", "routes", "distance")
    plan.use("behavior", "source result=A3.distance", "distance", "distance")
    for assumption in assumptions:
        plan.use("trust", "source/" + assumption, "distance", "distance")
    return plan, coverage.bind(plan, checked)


def report(plan, rows, comparison):
    require(trust.digest(canonical(comparison)) == plan.context["comparison"], "changed challenge binding")
    restored = coverage.reconcile(plan, rows)
    require(restored["diagnostic"] == "ACCEPTED", "missing restored coverage")
    restored["controls"] = coverage.controls(plan, rows, "F2/distance", "image")
    for omitted in ("routes", "refinement"):
        partial = coverage.reconcile(plan, {k: v for k, v in rows.items() if k != omitted})
        require(partial["diagnostic"] == "INCONCLUSIVE"
                and partial["obligations"]["distance"]["blocked"] == [omitted]
                and partial["obligations"]["image"]["blocked"] == ["distance"]
                and all(not partial["obligations"][k]["problems"] for k in a2.CALLERS),
                "local calls covered a missing composition link")
    return dict(diagnostic_only=True, restored=restored, incompatible=comparison)


def exercise(checker, calls, providers, artifacts, audits, targets, comparisons):
    reports = {}
    with phase(PHASE, checker=checker, entries=list(ENTRIES), views=list(coverage.VIEWS)) as details:
        for provider, revision in BINDINGS:
            key = provider + "/" + revision
            binding = provider, revision, *providers[provider]
            plan, rows = project(checker, calls, binding, providers["credit"],
                                 artifacts[provider + "-" + revision], audits[key],
                                 targets[key], comparisons[key])
            result = report(plan, rows, comparisons[key])
            print("Composition coverage " + canonical(result).decode("ascii").strip(), flush=True)
            reports[key] = dict(scope=plan.scope(), report=trust.digest(canonical(result)),
                                image=plan.context["artifact"]["sha256"], packet=plan.context["packet"])
        details.update(reports=reports)


def validate(observed):
    row = observed.get(PHASE)
    require(type(row) is dict and set(row) == {"checker", "entries", "views", "reports"}
            and row["entries"] == list(ENTRIES) and row["views"] == list(coverage.VIEWS)
            and trust.identity(row["checker"]), "missing A3 coverage scope")
    for label in ("j.coverage.a2", "a3.replay", "a3.integration", "f2.lower", "f2.mutations"):
        parent = observed.get(label)
        require(type(parent) is dict and parent.get("checker") == row["checker"], "changed coverage checker")
    # F2 runs the three exports once per provider. A3 replays both revisions.
    for label, field, count in (("a3.replay", "bindings", len(BINDINGS)),
                                ("a3.integration", "controls", 3),
                                ("f2.lower", "entries", len(ENTRIES) * len(f2.PROVIDERS))):
        actual = observed[label].get(field)
        require(type(actual) is int and actual == count, "incomplete A3 coverage work")
    cases = row["reports"]
    require(type(cases) is dict and set(cases) == {"/".join(pair) for pair in BINDINGS}
            and all(type(r) is dict and set(r) == {"scope", "report", "image", "packet"}
                    and all(map(trust.identity, r.values())) for r in cases.values()), "missing A3 coverage binding")
    artifacts = {key: dict(image=item["image"], packet=item["packet"]) for key, item in cases.items()}
    require(observed["a3.replay"].get("artifacts") == artifacts, "A3 artifact measurement drift")
    for key in ("scope", "report", "image"):
        require(len({r[key] for r in cases.values()}) == len(BINDINGS), "mixed A3 coverage bindings")
    packets = {p: {cases[p + "/" + rev]["packet"] for rev in a2.REVISIONS} for p in f2.PROVIDERS}
    require(all(len(ids) == 1 for ids in packets.values()) and len(set.union(*packets.values())) == 2,
            "mixed A3 coverage packets")
