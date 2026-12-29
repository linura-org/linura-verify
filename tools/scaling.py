"""I2 synthetic workloads for the Q14 dependency selector. No proof inputs or output."""

from dataclasses import dataclass
from graphlib import CycleError
from hashlib import sha256
import re

from tools.evidence import canonical
from tools.incremental import MAX_FACTS, MAX_PREMISES, Fact, Trial
from tools.repository import require


@dataclass(frozen=True)
class Case:
    name: str
    size: int
    changed: range
    affected: int
    branches: int = 1
    window: int = 0

    def graph(self):
        # Breadth-first tree numbering. The dense case instead imports the
        # preceding window, saturating the edge budget at each position.
        result = {"0": Fact(b"0")}
        for i in range(1, self.size):
            parents = (range(max(0, i - self.window), i) if self.window
                       else ((i - 1) // self.branches,))
            edges = tuple((str(slot), str(parent)) for slot, parent in enumerate(parents))
            result[str(i)] = Fact(b"0", edges)
        return result


CASES = (
    Case("small", 8, range(1), 8),
    Case("medium", 64, range(1), 64),
    Case("chain", MAX_FACTS, range(1), MAX_FACTS),
    Case("binary", MAX_FACTS, range(1), MAX_FACTS, branches=2),
    Case("star", MAX_FACTS, range(1), MAX_FACTS, branches=MAX_FACTS - 1),
    Case("subtree", MAX_FACTS, range(3, 4), 64, branches=2),
    Case("unchanged", MAX_FACTS, range(0), 0, branches=2),
    Case("leaf", MAX_FACTS, range(255, 256), 1, branches=2),
    Case("quarter", MAX_FACTS, range(192, 256), 64, branches=2),
    Case("half", MAX_FACTS, range(128, 256), 128, branches=2),
    Case("all", MAX_FACTS, range(256), 256, branches=2),
    Case("dense", MAX_FACTS, range(128, 129), 128, window=MAX_PREMISES),
)


def dimensions(graph):
    # Fixtures are constructed in premise order. Depth counts edges.
    depth = {}
    dependents = dict.fromkeys(graph, 0)
    for key, fact in graph.items():
        depth[key] = max((depth[parent] + 1 for _, parent in fact.edges), default=0)
        for _, parent in fact.edges:
            dependents[parent] += 1
    return dict(facts=len(graph), edges=sum(dependents.values()), depth=max(depth.values()),
                fanout=max(dependents.values()), fanin=max(len(f.edges) for f in graph.values()))


def evaluate(graph, selected, rows):
    """Each fixed-size result commits to its own input and ordered premise results."""
    for key in selected:
        fact = graph[key]
        inputs = [(role, parent, rows[parent].hex()) for role, parent in fact.edges]
        rows[key] = sha256(canonical([key, fact.value.hex(), inputs])).digest()
    return rows, b"".join(rows[key] for key in sorted(graph))


def measure(case, phase):
    graph = case.graph()
    roots = frozenset(graph)
    trial = Trial()
    seeds = []

    def seed(selected, rows):
        require(len(selected) == len(roots) and set(selected) == roots and not rows, "unexpected I2 seed")
        result = evaluate(graph, selected, rows)
        seeds.append(rows.copy())
        return result

    baseline = trial.compare(graph, roots, seed)
    require(len(seeds) == 2, "missing I2 seed comparison")
    before = seeds[-1]
    for i in case.changed:
        graph[str(i)] = Fact(b"1", graph[str(i)].edges)

    name = "i2." + case.name
    calls = []
    after = {}

    def replay(selected, rows):
        mode = "full" if calls else "selective"
        calls.append((selected, frozenset(rows)))
        with phase(f"{name}.{mode}", selected=len(selected), reused=len(rows)):
            result = evaluate(graph, selected, rows)
        if mode == "full":
            after.update(rows)
        return result

    with phase(name, **dimensions(graph), changed=len(case.changed), baseline=baseline["observation"]) as details:
        trace = trial.compare(graph, roots, replay)
        details.update(observation=trace["observation"])

    # Derive exact membership from two cold evaluations without consulting
    # the selector, its reverse index or its work trace.
    require(len(calls) == 2 and before.keys() == after.keys() == roots, f"incomplete evaluations for {name}")
    affected = {key for key in roots if before[key] != after[key]}
    require(len(affected) == case.affected, f"unexpected work for {name}")
    for (selected, reused), expected in zip(calls, (affected, roots), strict=True):
        require(len(selected) == len(expected) and set(selected) == expected and reused == roots - expected,
                f"incorrect selection for {name}")
    require(trace["rechecked"] == sorted(affected) and trace["reused"] == sorted(roots - affected)
            and not trace["refused"], f"incorrect trace for {name}")


def controls():
    chain = Case("chain", MAX_FACTS, range(0), 0).graph()
    cycle = chain | {"0": Fact(b"0", (("0", str(MAX_FACTS - 1)),))}
    wide = Fact(b"0", tuple((str(i), str(i)) for i in range(MAX_PREMISES + 1)))
    yield "i2.cycle", cycle, "cycle"
    yield "i2.too_many_facts", chain | {"extra": Fact(b"0")}, "invalid dependency count"
    yield "i2.too_many_premises", chain | {str(MAX_FACTS - 1): wide}, "invalid fact"


def rejection(graph, reason):
    return dict(facts=len(graph), edges=sum(len(f.edges) for f in graph.values()), rejection=reason)


def exercise(phase):
    def unexpected(*_):
        raise AssertionError("invalid I2 graph reached evaluation")

    for case in CASES:
        measure(case, phase)
    for name, graph, reason in controls():
        with phase(name, **rejection(graph, reason)):
            try:
                Trial().compare(graph, frozenset(graph), unexpected)
            except ValueError as exc:
                actual = "cycle" if isinstance(exc, CycleError) else str(exc)
                require(actual == reason, f"wrong I2 rejection for {name}")
            else:
                raise ValueError(f"accepted invalid graph for {name}")


def validate(observed):
    """Require coverage even on the first sample of a series."""
    expected = {name: rejection(graph, reason) for name, graph, reason in controls()}
    baselines = {}
    for case in CASES:
        name = "i2." + case.name
        details = observed.get(name, {})
        require(type(details) is dict, f"invalid details for {name}")
        for field in ("baseline", "observation"):
            digest = details.get(field)
            require(type(digest) is str and re.fullmatch("[a-f0-9]{64}", digest), f"missing {name} {field}")
        shape = (case.size, case.branches, case.window)
        require(baselines.setdefault(shape, details["baseline"]) == details["baseline"], f"baseline drift for {name}")
        require((details["baseline"] != details["observation"]) == bool(case.changed), f"wrong change for {name}")
        expected[name] = dict(**dimensions(case.graph()), changed=len(case.changed),
                              baseline=details["baseline"], observation=details["observation"])
        expected[name + ".selective"] = dict(selected=case.affected, reused=case.size - case.affected)
        expected[name + ".full"] = dict(selected=case.size, reused=0)
    actual = {name: value for name, value in observed.items() if name.startswith("i2.")}
    require(canonical(actual) == canonical(expected), "incorrect I2 coverage or work")
