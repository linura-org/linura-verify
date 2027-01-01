"""Build-only reconciliation of interpreted source plans with fresh replay."""

from dataclasses import asdict, dataclass, field, replace

from tools import evidence, incremental, replay, trust
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

VIEWS = ("implementation", "specification", "behavior", "proof", "correspondence", "trust")


@dataclass(frozen=True)
class Goal:
    """A closed projection of an exact statement, with ordered premise links."""
    root: str
    statement: str
    conclusion: str
    requires: tuple = ()
    hypotheses: tuple = ()
    bridge: bool = False


@dataclass(frozen=True)
class Finding:
    scope: str
    goal: Goal
    axioms: tuple
    authorization: str


@dataclass
class Plan:
    context: dict
    entries: tuple
    goals: dict = field(default_factory=dict)
    uses: dict = field(default_factory=lambda: {name: {} for name in VIEWS})
    excluded: dict = field(default_factory=lambda: {name: {} for name in VIEWS})

    def add(self, name, goal):
        require(name not in self.goals and goal.conclusion and trust.identity(goal.statement),
                "duplicate or incomplete coverage obligation")
        self.goals[name] = goal

    def use(self, view, item, entry, *needs):
        """Share a requirement across entries without losing the individual uses."""
        require(entry in self.entries and needs and len(needs) == len(set(needs)), "bad coverage use")
        row = self.uses[view].setdefault(item, {})
        require(entry not in row, "duplicate coverage use")
        row[entry] = needs

    def exclude(self, view, item, reason):
        require(reason and item not in self.excluded[view], "unjustified exclusion")
        self.excluded[view][item] = reason

    def scope(self):
        return trust.digest(canonical(asdict(self)))


def authorization(context, goal):
    """Bind the meaning and authority of each premise to this replay context."""
    allowed = context["assumptions"]
    require(all(allowed.get(k) for k in goal.hypotheses), "unknown coverage assumption")
    premises = {k: allowed[k] for k in goal.hypotheses}
    return trust.digest(canonical([context["authority"], context["checker"], context["validity"], premises]))


def bind(plan, checked):
    scope = plan.scope()
    return {key: Finding(scope, plan.goals[key], axioms, authorization(plan.context, plan.goals[key]))
            for key, axioms in checked.items()}


def reconcile(plan, findings):
    """Match exact goals inside one scope, then propagate gaps through the proof graph."""
    scope = plan.scope()
    require(plan.entries and len(set(plan.entries)) == len(plan.entries) and plan.context["target"]
            and all(trust.identity(plan.context[k]) for k in ("configuration", "subject", "checker", "packet")),
            "invalid coverage scope")
    facts = {key: incremental.Fact(canonical(asdict(goal)), tuple((p, p) for p in goal.requires))
             for key, goal in plan.goals.items()}
    order, _ = incremental.dependencies(facts)
    require(findings.keys() <= facts.keys(), "orphan coverage finding")
    inventory, matched, flags = {}, set(), set()
    for key in order:
        goal, finding = plan.goals[key], findings.get(key)
        problems = []
        if finding is None:
            problems.append("MISSING_BRIDGE" if goal.bridge else "OPEN_GOAL")
        else:
            if finding.scope != scope or finding.goal != goal:
                problems.append("INVALID_EVIDENCE")
                flags.add("invalid")
            if not replay.allowed_axioms(list(finding.axioms)) or finding.authorization != authorization(
                    plan.context, goal):
                problems.append("POLICY_VIOLATION")
                flags.add("invalid")
        blocked = [p for p in goal.requires if p not in matched]
        if blocked:
            problems.append("UNRESOLVED_PREMISE")
        if not problems:
            matched.add(key)
        inventory[key] = dict(expected=asdict(goal), observed=asdict(finding) if finding else None,
                              problems=problems, blocked=blocked, uses=[])

    views = {}
    for view in VIEWS:
        expected = plan.uses[view]
        excluded = plan.excluded[view]
        require(not expected.keys() & excluded.keys() and
                set().union(*(row.keys() for row in expected.values())) == set(plan.entries),
                "incomplete or excluded mandatory coverage")
        rows, gaps = [], []
        for item, uses in expected.items():
            for entry, needs in uses.items():
                require(set(needs) <= facts.keys(), "missing coverage obligation")
                index = len(rows)
                rows.append(dict(item=item, entry=entry, needs=needs))
                for key in needs:
                    inventory[key]["uses"].append([view, index])
                missing = [key for key in needs if key not in matched]
                if missing:
                    gaps.append(dict(index=index, item=item, entry=entry, missing=missing))
        failed = {row["index"] for row in gaps}
        views[view] = dict(expected=rows, matched=[i for i in range(len(rows)) if i not in failed],
                           gaps=gaps, excluded=excluded)
    require(all(row["uses"] for row in inventory.values()), "unmapped coverage obligation")
    blocked_entries = {gap["entry"] for view in views.values() for gap in view["gaps"]}
    progress = dict(required=len(facts), submitted=len(findings), matched=len(matched),
                    open=sorted(set(facts) - matched),
                    open_bridges=sorted(k for k in set(facts) - matched if plan.goals[k].bridge),
                    entries_without_gaps=sorted(set(plan.entries) - blocked_entries),
                    excluded={k: sorted(view["excluded"]) for k, view in views.items()},
                    assumption_keys=sorted(plan.context["assumptions"]))
    return dict(diagnostic_only=True, scope=scope, context=plan.context, entries=plan.entries,
                obligations=inventory, views=views, progress=progress,
                diagnostic=replay.summarize(set(facts), matched, set(), flags))


def operations(mapping):
    """Enumerate both branches and unused initializers in the checked R0 mapping."""
    def walk(path, term):
        op, *args = term
        if op in ("byte", "slot"):
            yield f"{path}/{op}:{args[0]}"
            return
        roles = {"if_gt": ("left", "right", "then", "else"), "add": ("left", "right"),
                 "sub": ("left", "right")}
        require(op in roles, "uninterpreted operation")
        yield f"{path}/{op}"
        if op in ("add", "sub"):
            yield f"{path}/fault"
        for label, child in zip(roles[op], args, strict=True):
            yield from walk(f"{path}/{label}", child)

    for name, value in mapping["bindings"]:
        yield from walk("let/" + name, value)
    yield from walk("return", mapping["result"])


def boundary(plan):
    plan.context.update(allow_axioms=["propext"], validity="consumer inputs for this experimental replay")
    plan.exclude("behavior", "physical deadlines", "adequate resources assumed")
    plan.exclude("correspondence", "native instructions", "no compiler theorem in this profile")


def source(plans, results, mappings):
    """Project only complete consumer-validated R0 conjunctions, never a worker's labels."""
    from tools import native, r0, source_decision, verification

    verification.validate_snapshot(dict(format=verification.FORMAT, operation="replay",
                                        plans=plans, evaluations=results))
    request = plans[native.ENTRIES[0]]["request"]
    audit = results[native.ENTRIES[0]]["audit"]
    require(set(mappings) == set(native.ENTRIES), "wrong coverage source inventory")
    context = dict(profile="R0", target=native.HOST, configuration=request["targets"][0]["configuration"]["sha256"],
                   subject=audit["subject"], checker=audit["checker"], packet=audit["packet"],
                   plans=verification._plan_id(plans), authority=request["policy"],
                   assumptions=dict(evidence.REGISTRY["assumptions"]), layers=dict(r0.LAYERS),
                   requirements={k: verification._guarantee(plans[k])["requirement"] for k in native.ENTRIES})
    plan = Plan(context, native.ENTRIES)
    boundary(plan)
    reasons = {"L2": "values only", "L3": "no unsafe operations", "L5": "sequential execution",
               "L7": "no persistent effects"}
    require({k for k, v in r0.LAYERS.items() if v == "excluded"} == reasons.keys(),
            "review R0 coverage exclusions")
    for layer, reason in reasons.items():
        plan.exclude("implementation", layer, reason)
    checked = {}
    for entry in plan.entries:
        original, result = plans[entry], results[entry]
        require(result["audit"]["assumptions"] == context["assumptions"], "stale R0 assumptions")
        mapping = mappings[entry]
        require(source_decision.ref("mapping", mapping) == original["request"]["mapping"]
                and mapping["entry"] == entry, "unbound coverage mapping")
        bridge = entry + "/B"
        for operation in ("body", *operations(mapping)):
            plan.use("implementation", operation, entry, bridge)
        plan.use("correspondence", "source-to-model/outcome+trace", entry, bridge)
        for node, finding in zip(original["graph"]["nodes"], result["decision"]["findings"], strict=True):
            label = node["claim"]
            statement = original["statements"][label]
            key = entry + "/" + label
            requires = tuple(entry + "/" + name for name in node["requires"])
            conclusion = statement.get("direction", statement["field"])
            goal = Goal(statement["root"], node["statement"]["sha256"], conclusion,
                        requires, tuple(node["assumptions"]), label == "B")
            plan.add(key, goal)
            plan.use("proof", label, entry, key)
            plan.use("specification", statement["field"], entry, key)
            for assumption in node["assumptions"]:
                plan.use("trust", label + "/" + assumption, entry, key)
            require(finding["outcomes"] == ["CHECKED"], "missing R0 replay")
            checked[key] = tuple(result["audit"]["root"]["axioms"])
        formula = original["statements"]["F"]
        plan.use("specification", "all byte pairs", entry, entry + "/D")
        for row in formula["cases"]:
            plan.use("specification", "case/" + ",".join(map(str, row)), entry, entry + "/F")
        for arm, row in formula["witnesses"].items():
            plan.use("specification", arm + "/" + ",".join(map(str, row)), entry, entry + "/D")
        for claim, outcome in (("T", "progress"), ("S", "no fault"), ("E", "empty trace"),
                               ("F", "result=" + formula["spec"])):
            plan.use("behavior", outcome, entry, entry + "/" + claim, bridge)
    return plan, bind(plan, checked)


def callers(checker, calls, binding, report):
    """A2.Linked projections from the simultaneous caller check embedded in A3."""
    from tools import a2, native, r0

    provider, revision, data, packet = binding
    require(trust.identity(checker) and provider in ("remaining", "strict") and revision in a2.REVISIONS,
            "unsupported coverage binding")
    sources, discovered = a2.inventory(native.ROOT)
    original = sources["strict"] if provider == "strict" else native.read_unit(
        native.ROOT / "crates" / native.PACKAGE / "src" / "remaining.rs")
    require(original == data and 0 < len(packet) <= native.MAX_PACKET and canonical(calls) == canonical(discovered),
            "changed A2 bindings")
    graph = a2.dependencies(checker, calls, provider, data, packet, revision)
    incremental.dependencies(graph)
    a2.findings(report, dict(provider=provider, revision=revision, callers=list(a2.CALLERS)))
    subject = {k: canonical([v.value.hex(), v.edges]) for k, v in graph.items()}
    context = dict(profile="A2", target=native.HOST, configuration=checker,
                   subject=replay.identity(subject), checker=checker, packet=trust.digest(packet),
                   provider=provider, revision=revision,
                   authority="A2/v1 reviewed assumptions (ADR 0015)",
                   assumptions=dict(frontend="interpreted source and Rust module bindings",
                                    model="shared byte primitives and caller requirements",
                                    kernel="pinned kernel and proof reconstruction",
                                    host="build environment and replay host",
                                    resources="adequate execution resources"))
    assumptions = tuple(context["assumptions"])
    plan = Plan(context, a2.CALLERS)
    boundary(plan)
    plan.exclude("implementation", "dynamic dispatch", "A2.Call resolves one direct tail call")

    def add(key, root, conclusion, requires=(), *, bridge=False):
        statement = trust.digest(canonical([context["subject"], key, root, conclusion, requires, assumptions]))
        plan.add(key, Goal(root, statement, conclusion, requires, assumptions, bridge))

    add("provider", "Replay.provider", "R0.Guarantee/" + provider, bridge=True)
    add("adjust", "Replay.imported", "provider-to-adjust/" + revision, ("provider",), bridge=True)
    implementation = r0.Parser(data).unit(provider)
    for entry in a2.CALLERS:
        slots = calls[entry]["result"][-2:]
        spec = f"A2.{entry}Spec"
        add(entry, "Replay." + entry, "A2.Linked/" + spec, ("adjust",))
        plan.use("implementation", f"return adjust({slots[0]},{slots[1]})", entry, entry)
        for op in ("body", *operations(implementation)):
            plan.use("implementation", provider + "/" + op, entry, "provider")
        plan.use("specification", "all byte pairs/" + spec, entry, entry)
        plan.use("specification", "shared contract/" + revision, entry, "adjust")
        for outcome in ("progress", "no fault", "empty trace", "result=" + spec):
            plan.use("behavior", outcome, entry, entry)
        for key in ("provider", "adjust", entry):
            plan.use("proof", key, entry, key)
        plan.use("correspondence", "provider source to model", entry, "provider")
        plan.use("correspondence", "provider to required import", entry, "adjust")
        plan.use("correspondence", "caller source to ordered call", entry, entry)
        for premise in context["assumptions"]:
            plan.use("trust", premise, entry, "provider", "adjust", entry)
    checked = dict(provider=tuple(report["localAxioms"]), adjust=tuple(report["importAxioms"]))
    checked.update({row["entry"]: tuple(row["axioms"]) for row in report["callers"]})
    return plan, bind(plan, checked)


def controls(plan, findings, functional, bridge):
    """Preserve all root names in Q03. Keep open and invalid bridges distinct in Q10."""
    def substitute(key, **changes):
        item = findings[key]
        return reconcile(plan, findings | {key: replace(item, goal=replace(item.goal, **changes))})

    goal = findings[functional].goal
    weak = substitute(functional, hypotheses=(*goal.hypotheses, goal.conclusion), conclusion="True")
    require(weak["diagnostic"] == "INVALID" and weak["views"]["behavior"]["gaps"],
            "hypothesis counted as behavior")
    missing = reconcile(plan, {k: v for k, v in findings.items() if k != bridge})
    reverse = substitute(bridge, conclusion="reverse/" + findings[bridge].goal.conclusion)
    require(missing["diagnostic"] == "INCONCLUSIVE" and missing["views"]["correspondence"]["gaps"]
            and reverse["diagnostic"] == "INVALID", "bridge gap hidden")

    # Q17 is a synthetic matrix over the same requirements. Never claim replay
    # occurred for either target. Each lacks the other half of the same plan.
    halves = []
    for side in range(2):
        context = dict(plan.context, target=f"simulation-{side}")
        trial = replace(plan, context=context)
        scope = trial.scope()
        partial = {key: replace(row, scope=scope) for i, (key, row) in enumerate(findings.items()) if i % 2 == side}
        result = reconcile(trial, partial)
        require(result["diagnostic"] == "INCONCLUSIVE", "partial target passed")
        halves.append((trial, partial))
    left, right = halves
    pooled = left[1] | right[1]
    require(pooled.keys() == findings.keys()
            and all(reconcile(p, pooled)["diagnostic"] == "INVALID" for p, _ in halves),
            "coverage pooled across targets")
    return dict(Q03=dict(outcome=weak["diagnostic"], gaps=weak["views"]["behavior"]["gaps"],
                         altered=weak["obligations"][functional]["observed"]["goal"]),
                Q10=dict(outcome=missing["diagnostic"], gaps=missing["views"]["correspondence"]["gaps"],
                         reversed=reverse["diagnostic"]),
                Q17=[dict(target=p.context["target"], partial=sorted(rows), outcome="INCONCLUSIVE")
                     for p, rows in halves])


def source_counts(root, mappings):
    """Count complete R0 units only. Reconstruct the exact mapping before counting its operations."""
    from tools import native, r0

    require(set(mappings) == set(native.ENTRIES), "incomplete measured source inventory")
    counts = {}
    for entry in native.ENTRIES:
        path = root / "crates" / native.PACKAGE / "src" / f"{entry}.rs"
        require(path.resolve() == path and path.is_file(), "moved measured source")
        data = native.read_unit(path)
        mapped = r0.Parser(data).unit(entry)
        require(canonical(mapped) == canonical(mappings[entry]), "changed measured source")
        paths = list(operations(mapped))
        counts[entry] = dict(source=mapped["source"], nonblank_lines=sum(bool(line.strip()) for line in data.splitlines()),
                             bindings=len(mapped["bindings"]), operation_sites=len(paths),
                             constructs=sorted({path.split("/")[-1].split(":")[0] for path in paths}))
    return counts


def emit(plan, findings, functional, bridge, *, source_scope=None):
    report = reconcile(plan, findings)
    require(report["diagnostic"] == "ACCEPTED" and not any(view["gaps"] for view in report["views"].values()),
            "incomplete proof coverage")
    if source_scope is not None:
        require(plan.context["profile"] == "R0", "outside measured Rust profile")
        report["progress"]["interpreted_source"] = source_counts(*source_scope)
    report["controls"] = controls(plan, findings, functional, bridge)
    print("Proof coverage " + canonical(report).decode("ascii").rstrip(), flush=True)
    return trust.digest(canonical(report))


def exercise_source(root, work, packet, policy, build, checked):
    from tools import native, source_decision

    with phase("j.coverage.r0", views=list(VIEWS), entries=list(native.ENTRIES)) as details:
        checker = native.source_checker(root, policy)
        subject = native.source_identity(root, work, work, work, policy, build)
        plans = source_decision.plan(root, build, subject, checker, native.HOST, native.ENTRIES)
        checked("SourceReplay", native.ENTRIES)
        report = native.source_report(work, packet, policy, build)
        results = source_decision.complete(root, plans, packet, report, checker, native.HOST, native.ENTRIES)
        plan, findings = source(plans, results, build["mappings"])
        digest = emit(plan, findings, "credit/F", "credit/B", source_scope=(root, build["mappings"]))
        details.update(report=digest, packet=report["packet"], plan=plan.context["plans"])


def exercise_callers(checker, calls, providers, audits):
    from tools import a2

    with phase("j.coverage.a2", views=list(VIEWS), entries=list(a2.CALLERS), checker=checker) as details:
        reports = {}
        for provider in ("remaining", "strict"):
            for revision in a2.REVISIONS:
                key = provider + "/" + revision
                binding = provider, revision, *providers[provider]
                plan, findings = callers(checker, calls, binding, audits[key]["calls"])
                reports[key] = emit(plan, findings, a2.CALLERS[0], "adjust")
        details.update(reports=reports)


def validate(observed):
    from tools import a2, native

    r0, linked = observed.get("j.coverage.r0"), observed.get("j.coverage.a2")
    base, parent = observed.get("r0.direct_store"), observed.get("a3.replay")
    require(all(type(row) is dict for row in (r0, linked, base, parent))
            and set(r0) == {"views", "entries", "report", "plan", "packet"}
            and set(linked) == {"views", "entries", "checker", "reports"}
            and r0["views"] == linked["views"] == list(VIEWS)
            and r0["entries"] == list(native.ENTRIES) and linked["entries"] == list(a2.CALLERS)
            and all(trust.identity(r0[k]) and r0[k] == base.get(k) for k in ("plan", "packet"))
            and trust.identity(r0["report"]) and trust.identity(linked["checker"])
            and linked["checker"] == parent.get("checker"), "incomplete proof coverage measurement")
    reports = linked["reports"]
    require(type(reports) is dict and set(reports) == {p + "/" + v for p in ("remaining", "strict")
                                                      for v in a2.REVISIONS}
            and all(map(trust.identity, reports.values())) and len(set(reports.values())) == len(reports),
            "mixed caller coverage measurement")
