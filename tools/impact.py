"""Cross-check Q14 root selection in Lean. No cached result or admission authority."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import benchmark, incremental, native, real_workload, replay, trust
from tools.evidence import canonical
from tools.repository import require

PHASE = "impact.roots"
CASES = (*real_workload.SELECTED, *(name for name in real_workload.CONTROLS if name != "interrupted"))
SOURCES = ("lean/Impact.lean", "tools/impact.py", "tools/q14.py", "tools/real_workload.py",
           "tools/incremental.py", "tools/native.py", "lean-toolchain", "tools/lean-linux.sha256")


def claim(prior, current, roots, revoked, selected):
    """Intern equal byte strings and role names jointly across generations. Retain every ordered edge."""
    for graph in (prior, current):
        if graph:
            incremental.dependencies(graph)
    require(roots and roots <= current.keys() and set(revoked) <= current.keys()
            and selected == sorted(set(selected)) and set(selected) <= roots, "invalid root projection")
    names = {name: i for i, name in enumerate(sorted(prior.keys() | current.keys()))}
    facts = (*prior.values(), *current.values())
    values = {value: i for i, value in enumerate(sorted({f.value for f in facts}))}
    roles = {role: i for i, role in enumerate(sorted({r for f in facts for r, _ in f.edges}))}

    def rows(graph):
        return [dict(key=names[k], value=values[graph[k].value],
                     imports=[[roles[r], names[p]] for r, p in graph[k].edges]) for k in sorted(graph)]

    # Supply a derivation order, independently of the selector's reverse indexes.
    # Lean recomputes seeds and edges from both tables and checks every step.
    seen = set(revoked) if revoked else {k for k in names if prior.get(k) != current.get(k)}
    order = sorted(seen)
    for key in order:
        for graph in ((current,) if revoked else (prior, current)):
            for child, fact in sorted(graph.items()):
                if child not in seen and any(parent == key for _, parent in fact.edges):
                    seen.add(child)
                    order.append(child)
    return dict(prior=rows(prior), current=rows(current), revoked=sorted(names[k] for k in revoked),
                roots=sorted(names[k] for k in roots), order=[names[k] for k in reversed(order)],
                selected=[names[k] for k in selected])


def controls(rows):
    for row in rows:
        first = row["roots"][0]
        yield dict(row, selected=sorted(set(row["selected"]) ^ {first}))
    # Neither a seedless cycle nor a true seed missing from the witness is justified.
    cycle = [dict(key=0, value=0, imports=[[0, 0]])]
    yield dict(prior=cycle, current=cycle, revoked=[], roots=[0], order=[0], selected=[0])
    yield dict(prior=[], current=cycle, revoked=[], roots=[0], order=[], selected=[])
    # Even though the parent ID is unchanged, replacing its role changes the caller.
    left = [dict(key=0, value=0, imports=[]), dict(key=1, value=1, imports=[[0, 0]])]
    right = [left[0], dict(left[1], imports=[[1, 0]])]
    yield dict(prior=left, current=right, revoked=[], roots=[1], order=[], selected=[])


def sources():
    return {path: (native.ROOT / path).read_bytes() for path in SOURCES}


def digest(row):
    return sha256(canonical(row)).hexdigest()


def scope(inputs, links):
    require(set(links) == set(CASES) and all(trust.identity(pin) for pin in links.values()),
            "missing impact certificate")
    return dict(checker=replay.identity(inputs), cases=len(CASES), controls=len(CASES) + 3,
                claims=digest(links))


def validate(observed):
    links = {}
    for case in CASES:
        trial = observed.get("q14." + case)
        require(type(trial) is dict and trust.identity(trial.get("plans"))
                and trust.identity(trial.get("impact")), "missing Q14 impact")
        links[case] = digest([trial["plans"], trial["impact"]])
    require(benchmark.comparable(observed.get(PHASE)) == benchmark.comparable(scope(sources(), links)),
            "changed impact proof scope")


def exercise(compiler, parent, trials):
    require(trials.keys() == set(CASES), "incomplete selector history")
    rows = [trials[label][1] for label in CASES]
    negatives = list(controls(rows))
    inputs = sources()
    links = {name: digest([plan, digest(row)]) for name, (plan, row) in trials.items()}
    details = scope(inputs, links)
    data = canonical(rows + negatives)
    expected = canonical([True] * len(rows) + [False] * len(negatives))
    require(len(negatives) == details["controls"] and len(data) <= native.MAX_PACKET, "bad impact corpus")
    with benchmark.phase(PHASE, **details), TemporaryDirectory(dir=parent) as directory:
        work = Path(directory)
        stage, _, _, execute = native.lean_tools(compiler, native.ROOT / "lean", work)
        name = stage("Impact")
        packet = work / "impact.json"
        packet.write_bytes(data)
        require((work / name).read_bytes() == inputs["lean/Impact.lean"], "different impact driver")
        require(execute(name, cwd=work, limit=len(expected)) == expected, "Q14 root projection disagrees")
        require(sources() == inputs and packet.read_bytes() == data
                and (work / name).read_bytes() == inputs["lean/Impact.lean"], "changed impact inputs")
    print(f"Q14 impact proof checked {len(rows)} selections and rejected {len(negatives)} controls.", flush=True)
