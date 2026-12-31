"""I2 hash controls on the same edit and topology as the A4 closure trials."""

import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import a4, graph_replay, incremental, native, scaling  # noqa: E402
from tools.benchmark import phase  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402


def ordered(graph):
    order, _ = incremental.dependencies(graph)
    return {key: graph[key] for key in order}


def fixture(before, after, roots, context):
    """Keep ordered edges, replace each value by one changed/unchanged bit."""
    prior, _, baseline = graph_replay.prepare(before, roots, context, {})
    current, _, subject = graph_replay.prepare(after, roots, context, {})
    require(prior.keys() == current.keys(), "paired control requires stable fact names")
    old = ordered({name: incremental.Fact(b"0", fact.edges) for name, fact in prior.items()})
    new = ordered({name: incremental.Fact(b"1" if fact.value != prior[name].value else b"0", fact.edges)
                   for name, fact in current.items()})
    # Two cold hash passes determine exact membership without the reverse index.
    previous, first = scaling.evaluate(old, tuple(old), {})
    latest, second = scaling.evaluate(new, tuple(new), {})
    changed = sorted(k for k in new if old[k] != new[k])
    affected = sorted(k for k in new if previous[k] != latest[k])
    require(changed and affected and baseline != subject, "ineffective paired edit")
    scope = dict(baseline=baseline, subject=subject, before=scaling.dimensions(old),
                 after=scaling.dimensions(new), changed=changed, affected=affected,
                 roots=sorted(set(affected).intersection(roots)),
                 seed_hash=graph_replay.digest(first), result_hash=graph_replay.digest(second))
    return old, new, scope


def cases(original, edit):
    removed = edit(original, "remove")
    yield "private", "seed_private", original, edit(original, "private")
    yield "shared", "seed_shared", original, edit(original, "shared")
    yield "remove", "seed_remove", original, removed
    yield "detached", "repair", removed, edit(removed, "private")


def selections(graph, scope):
    keys = sorted(graph)
    for mode, selected in (("selective", scope["affected"]), ("full", keys)):
        yield mode, dict(subject=scope["subject"], selected=selected, reused=sorted(set(keys) - set(selected)))


def measure(label, old, new, scope):
    trial = incremental.Trial()
    roots = frozenset(old)
    seed = trial.compare(old, roots, lambda selected, rows: scaling.evaluate(old, selected, rows))
    require(seed["observation"] == scope["seed_hash"], "paired baseline disagreement")
    modes = list(selections(new, scope))
    prefix = "paired." + label

    def callback(selected, rows):
        require(modes, "extra paired callback")
        mode, expected = modes.pop(0)
        require(sorted(selected) == expected["selected"] and sorted(rows) == expected["reused"],
                "paired selector disagrees with cold rows")
        with phase(prefix + "." + mode, **expected):
            return scaling.evaluate(new, selected, rows)

    with phase(prefix, **scope):
        trace = trial.compare(new, roots, callback)
        require(not modes and trace["observation"] == scope["result_hash"]
                and trace["rechecked"] == scope["affected"], "paired replay disagreement")


def exercise(original, roots, context, edit, work):
    for label, _, before, after in cases(original, edit):
        old, new, scope = fixture(before, after, roots, context)
        require(scope["roots"] == sorted(work[label]), "paired A4 work disagreement")
        measure(label, old, new, scope)


def validate(observed, roots, edit, context):
    """Reconstruct the Rust edits and both digest generations from reviewed inputs."""
    require(graph_replay.digest(context) == observed["graph"]["context"],
            "wrong paired graph context")
    original = a4.read_crate(native.ROOT / "profiles/relay")
    expected = {}
    for label, seed, before, after in cases(original, edit):
        _, new, scope = fixture(before, after, roots, context)
        require(observed["graph." + seed]["subject"] == scope["baseline"]
                and observed["graph." + label]["subject"] == scope["subject"]
                and observed["graph." + label + ".selective"]["selected"] == scope["roots"],
                "paired graph scope or work mismatch")
        # These edits submit only fresh tables. No prior image is supplied.
        plan = a4.extract(after, roots)
        for mode, keys in (("selective", scope["roots"]), ("full", roots)):
            batch = [[graph_replay.projection(plan, key), None] for key in keys]
            size = len(canonical(batch)) if batch else 0
            row = observed["graph." + label + "." + mode]
            require(row["packet_bytes"] == size, "wrong paired A4 packet size")
        prefix = "paired." + label
        expected[prefix] = scope
        for mode, selected in selections(new, scope):
            expected[prefix + "." + mode] = selected
    actual = {name: row for name, row in observed.items() if name.startswith("paired.")}
    require(canonical(actual) == canonical(expected), "wrong paired graph measurements")


def preview():
    """Preview topology without asserting that any timed work has run."""
    from tools import graph_checks

    files = a4.read_crate(native.ROOT / "profiles/relay")
    shapes = {}
    for label, _, before, after in cases(files, graph_checks.edit):
        _, _, scope = fixture(before, after, graph_checks.ROOTS, b"I2 shape preview")
        shapes[label] = {k: scope[k] for k in ("before", "after", "changed", "affected", "roots")}
    return dict(diagnostic_only=True, measured=False, topology=shapes)


def report(record):
    """Read the entire I1 sample through the existing offline workload validator."""
    from tools import real_workload

    sample = real_workload.summarize(record, native.ROOT)
    phases = sample["phases"]
    pairs = {}
    for name in sorted(phases):
        if not name.startswith("paired.") or name.count(".") != 1:
            continue
        label = name.split(".")[1]
        control = json.loads(phases[name]["details"])
        hashes, kernel = {}, {}
        for mode in ("selective", "full"):
            synthetic = phases[name + "." + mode]
            actual = phases["graph." + label + "." + mode]
            detail = json.loads(actual["details"])
            hashes[mode] = dict(facts=json.loads(synthetic["details"])["selected"],
                                wall_ns=synthetic["wall_ns"], cpu_ns=synthetic["cpu_ns"])
            kernel[mode] = dict(roots=detail["selected"], submitted=detail["submitted"],
                                packet_bytes=detail["packet_bytes"], workers=detail["workers"],
                                wall_ns=actual["wall_ns"], cpu_ns=actual["cpu_ns"])
        setup = phases["graph." + label + ".invalidation"]
        pairs[label] = dict(scope=control, hash_callbacks=hashes, a4_callbacks=kernel,
                            a4_invalidation_ns=dict(wall=setup["wall_ns"], cpu=setup["cpu_ns"]))
    require(set(pairs) == {"private", "shared", "remove", "detached"}, "missing paired workloads")
    return dict(diagnostic_only=True, run=sample["run"], workload=sample["benchmark_workload"],
                pairs=pairs, unpaired_controls=["fallback", "stale", "repair"])


if __name__ == "__main__":
    from tools import real_workload

    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -I -B tools/paired_graph.py (--preview | SAMPLE.json)")
    try:
        result = preview() if sys.argv[1] == "--preview" else report(real_workload.read_sample(sys.argv[1]))
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
