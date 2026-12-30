"""Build-only reconciliation of interpreted source plans with fresh replay."""

from dataclasses import asdict, dataclass, field, replace

from tools import incremental, replay, trust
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


def reconcile(plan, findings):
    """Match exact goals inside one scope, then propagate gaps through the proof graph."""
    scope = plan.scope()
    require(plan.entries and len(set(plan.entries)) == len(plan.entries)
            and plan.context["target"] and plan.context["configuration"], "empty coverage scope")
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
        elif finding.scope != scope or finding.goal != goal or not replay.allowed_axioms(list(finding.axioms)):
            problems.append("INVALID_EVIDENCE")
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
                    gaps.append(dict(index=index, missing=missing))
        failed = {row["index"] for row in gaps}
        views[view] = dict(expected=rows, matched=[i for i in range(len(rows)) if i not in failed],
                           gaps=gaps, excluded=excluded)
    require(all(row["uses"] for row in inventory.values()), "unmapped coverage obligation")
    return dict(scope=scope, context=plan.context, entries=plan.entries, obligations=inventory, views=views,
                diagnostic=replay.summarize(set(facts), matched, set(), flags))
