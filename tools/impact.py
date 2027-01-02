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
    orders = [incremental.dependencies(graph)[0] if graph else () for graph in (prior, current)]
    require(roots and roots <= current.keys() and set(revoked) <= current.keys()
            and selected == sorted(set(selected)) and set(selected) <= roots, "invalid root projection")
    names = {name: i for i, name in enumerate(sorted(prior.keys() | current.keys()))}
    facts = (*prior.values(), *current.values())
    values = {value: i for i, value in enumerate(sorted({f.value for f in facts}))}
    roles = {role: i for i, role in enumerate(sorted({r for f in facts for r, _ in f.edges}))}

    def rows(graph):
        return [dict(key=names[k], value=values[graph[k].value],
                     imports=[[roles[r], names[p]] for r, p in graph[k].edges]) for k in sorted(graph)]

    def levels(graph, order):
        # The selector's existing traversal proposes levels. Lean checks
        # exact ordered coverage and the longest path at every declaration.
        depth = {}
        for key in order:
            depth[key] = max((depth[parent]+1 for _, parent in graph[key].edges), default=0)
        return [[names[key], depth[key]] for key in sorted(graph)]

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
                before=levels(prior, orders[0]), after=levels(current, orders[1]),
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


def malformed():
    """Each invalid table or root set still meets the old reachability predicate."""
    leaf = dict(key=0, value=0, imports=[])
    parent = dict(key=1, value=1, imports=[[0, 0]])
    graph = [leaf, parent]
    base = dict(prior=graph, current=graph, revoked=[], roots=[1], order=[], selected=[])
    for roots in ([], [2], [1, 1], [1, 0]):
        yield dict(base, roots=roots)
    yield dict(base, prior=[leaf, *graph])
    yield dict(base, current=[*graph, parent])
    yield dict(base, current=list(reversed(graph)))
    for deps in ([[0, 2]], [[0, 0], [0, 0]], [[i, 0] for i in range(incremental.MAX_PREMISES + 1)]):
        bad = [leaf, dict(parent, imports=deps)]
        yield dict(base, prior=bad, current=bad)
    oversized = [dict(leaf, key=i) for i in range(incremental.MAX_FACTS + 1)]
    yield dict(base, prior=oversized, current=oversized)
    yield dict(base, revoked=[2], order=[2])
    yield dict(base, revoked=[1, 1], order=[1], selected=[1])
    yield dict(base, revoked=[1], order=[1, 1], selected=[1])


def boundaries():
    """Retain the largest admitted tables and distinct roles sharing one premise."""
    graph = [dict(key=i, value=i, imports=[]) for i in range(incremental.MAX_FACTS)]
    graph[-1]["imports"] = [[i, 0] for i in range(incremental.MAX_PREMISES)]
    ranks = [[i, int(i == len(graph)-1)] for i in range(len(graph))]
    yield dict(prior=graph, current=graph, revoked=[], roots=[len(graph)-1], order=[], selected=[],
               before=ranks, after=ranks)
    # During denial an unrelated edited declaration need not match its prior bytes.
    current = [dict(key=i, value=i, imports=[] if not i else [[0, i-1]]) for i in range(4)]
    prior = [dict(row, value=0) for row in current]
    ranks = [[i, i] for i in range(4)]
    yield dict(prior=prior, current=current, revoked=[3], roots=[2, 3], order=[3], selected=[3],
               before=ranks, after=ranks)


def depth_cases():
    """Each edit has independent prior and current orders, even if the union cycles."""
    fact = incremental.Fact
    leaf = fact(b"leaf")
    edge = fact(b"user", (("first", "a"), ("second", "a")))
    first = {"a": leaf, "b": edge}
    second = {"a": fact(b"user", (("first", "b"),)), "b": leaf}
    yield claim(first, second, {"a", "b"}, (), ["a", "b"])
    chain = {f"k{i}": fact(b"step", (("p", f"k{i-1}"),)) if i else leaf
             for i in range(incremental.MAX_FACTS)}
    yield claim(chain, chain, {f"k{incremental.MAX_FACTS-1}"}, (), [])
    # Longest-path distance, not use count, shortest path or position in the table.
    diamond = dict(first, c=edge, d=fact(b"join", (("short", "a"), ("l", "b"), ("r", "c"))))
    yield claim(diamond, diamond, {"a", "d"}, (), [])


def depth_controls():
    """The original selection and domain are valid in every one of these controls."""
    flip, _, diamond = depth_cases()
    yield dict(flip, before=flip["after"])
    yield dict(flip, after=flip["before"])
    ranks = diamond["after"]
    for bad in ([], ranks[:-1], [*ranks, [4, 0]], [*ranks[:2], *ranks[1:]], ranks[::-1],
                [[0, 1], *ranks[1:]], [*ranks[:-1], [3, 1]], [*ranks[:-1], [3, 3]],
                [*ranks[:-1], [3, len(ranks)]]):
        yield dict(diamond, after=bad)
    leaf = dict(key=0, value=0, imports=[])
    cyclic = [leaf, dict(key=1, value=0, imports=[[0, 2]]), dict(key=2, value=0, imports=[[0, 1]])]
    plain = [dict(leaf, key=i) for i in range(3)]
    order = [[0, 0], [1, 1], [2, 2]]
    base = dict(prior=cyclic, current=cyclic, before=order, after=order,
                roots=[0], selected=[], order=[], revoked=[])
    yield base
    yield dict(base, roots=[2])
    yield dict(base, prior=plain, before=[[i, 0] for i in range(3)],
               revoked=[0], selected=[0], order=[0])
    yield dict(base, current=plain, after=[[i, 0] for i in range(3)],
               revoked=[0], selected=[0], order=[0])
    loop = [dict(leaf, imports=[[0, 0]])]
    yield dict(base, prior=loop, current=loop, before=[[0, 0]], after=[[0, 0]])


def sources():
    return {path: (native.ROOT / path).read_bytes() for path in SOURCES}


def digest(row):
    return sha256(canonical(row)).hexdigest()


def scope(inputs, links):
    require(set(links) == set(CASES) and all(trust.identity(pin) for pin in links.values()),
            "missing impact certificate")
    return dict(checker=replay.identity(inputs), cases=len(CASES), controls=len(CASES) + 3,
                claims=digest(links), domain_controls=14, boundary_cases=2,
                depth_cases=3, depth_controls=16,
                depth_digest=digest([list(depth_cases()), list(depth_controls())]),
                boundary_digest=digest([list(malformed()), list(boundaries())]))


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
    invalid, valid = list(malformed()), list(boundaries())
    require(len(invalid) == details["domain_controls"] and len(valid) == details["boundary_cases"],
            "missing domain trials")
    require(len(negatives) == details["controls"], "bad impact controls")
    depths, wrong = list(depth_cases()), list(depth_controls())
    require(len(depths) == details["depth_cases"] and len(wrong) == details["depth_controls"],
            "missing depth controls")
    with benchmark.phase(PHASE, **details):
        check(compiler, parent, inputs, rows, negatives, invalid, valid + depths, wrong)
    print(f"Q14 checked {len(depths)} depth boundaries and rejected {len(wrong)} depth controls.", flush=True)
    print(f"Q14 checked {len(valid)} boundary cases and rejected {len(invalid)} malformed domains.", flush=True)
    print(f"Q14 impact proof checked {len(rows)} selections and rejected {len(negatives)} controls.", flush=True)


def check(compiler, parent, inputs, rows, negatives, invalid, valid, wrong=()):
    """Run the same proof and domain audit on consumer-supplied projections."""
    # Only the legacy negative probes can omit their depth proposals.
    reject = [dict({"before": [], "after": []}, **row) for row in negatives + invalid]
    data = canonical(rows + reject + valid + list(wrong))
    expected = canonical([[True, True, True]] * len(rows) + [[False, False, False]] * len(negatives)
                         + [[True, False, False]] * len(invalid) + [[True, True, True]] * len(valid)
                         + [[True, True, False]] * len(wrong))
    require(rows and negatives and len(data) <= native.MAX_PACKET, "bad impact corpus")
    with TemporaryDirectory(dir=parent) as directory:
        work = Path(directory)
        stage, _, _, execute = native.lean_tools(compiler, native.ROOT / "lean", work)
        name = stage("Impact")
        packet = work / "impact.json"
        packet.write_bytes(data)
        require((work / name).read_bytes() == inputs["lean/Impact.lean"], "different impact driver")
        require(execute(name, cwd=work, limit=len(expected)) == expected, "Q14 root projection disagrees")
        require(sources() == inputs and packet.read_bytes() == data
                and (work / name).read_bytes() == inputs["lean/Impact.lean"], "changed impact inputs")
