"""Reviewed A4 workload and measurements for the Q14 selector."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a4, graph_replay, native, paired_graph, r0, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.incremental import Trial
from tools.repository import require

ROOTS = ("charge::net", "refund::net")
PRIVATE = (ROOTS[0],)
EDITS = {
    "private": ("correction.rs", b"x + 0u8", b"x - 0u8"),
    "shared": ("common.rs", b"x - y", b"x - y + 0u8"),
    "remove": ("charge.rs", b"crate::correction::identity(x, y)", b"x"),
}
WORK = {"seed_" + label: ROOTS for label in EDITS} | {
    "private": PRIVATE, "shared": ROOTS, "remove": PRIVATE, "fallback": ROOTS,
    "stale": PRIVATE, "repair": ROOTS, "detached": (),
}


def edit(files, label):
    path, before, after = EDITS[label]
    require(files[path].count(before) == 1, "graph edit no longer applies")
    return files | {path: files[path].replace(before, after)}


def scenarios(original, context, run, preflight):
    """Start each edit with a fresh seed. Never copy a generation between trials."""
    costs = {}

    def step(label, files, **kwargs):
        trace, images, cost = graph_replay.compare(trial, label, files, ROOTS, context, run, **kwargs)
        costs[label] = cost
        expected = WORK[label]
        rejected = label == "stale"
        require(trace["rechecked"] == sorted(expected) and trace["reused"] == sorted(set(ROOTS) - set(expected))
                and trace["refused"] == (list(PRIVATE) if rejected else [])
                and (trace.get("reason") == "KERNEL_REJECTED_IMAGE" if rejected else "observation" in trace)
                and (trial.index is None) == rejected, f"wrong graph work for {label}")
        print("Graph replay " + json.dumps(dict(change=label, trace=trace, wall_ns=cost), sort_keys=True), flush=True)
        return images

    preflight(original)
    for label in EDITS:
        trial = Trial()
        before = step("seed_" + label, original)
        changed = edit(original, label)
        preflight(changed)
        after = step(label, changed)
        require({name for name in ROOTS if before[name] != after[name]} == set(WORK[label]),
                "unexpected image changes")
        if label == "private":
            trial.index["/correction::identity"].clear()
            require(step("fallback", changed) == after, "index rebuild changed images")
        if label == "remove":
            bad = step("stale", changed, images={PRIVATE[0]: before[PRIVATE[0]]}, reject=PRIVATE[0])
            require(not bad and step("repair", changed) == after, "failed image repair")
            detached = edit(changed, "private")
            preflight(detached)
            require(step("detached", detached) == after, "removed dependency still in image")

    paired_graph.exercise(original, ROOTS, context, edit, WORK)

    # Count the edits and recovery steps once. Common seed and Rust preparation
    # are included separately in the enclosing benchmark.
    require(costs.keys() == WORK.keys(), "missing graph experiment")
    changes = {label: row for label, row in costs.items() if not label.startswith("seed_")}
    totals = {field: sum(row[field] for row in changes.values())
              for field in ("invalidation", "selective_total", "full")}
    regressions = [label for label, row in changes.items() if row["regression"]]
    print("Graph totals " + json.dumps(dict(wall_ns=totals, regressions=regressions), sort_keys=True), flush=True)


def scope(checker):
    require(type(checker) is str and re.fullmatch("[0-9a-f]{64}", checker), "invalid graph checker")
    return canonical(dict(checker=checker, flags=r0.compiler_flags(native.HOST)))


def exercise(work, stage, isolated, run, checker):
    """Use only the repository workload for the Rust build and restricted kernel."""
    folder = native.ROOT / "profiles/relay"
    original = a4.read_crate(folder)
    require(set(original) == {"lib.rs", "refund.rs", *(edit[0] for edit in EDITS.values())}, "unexpected graph files")
    entry = stage("GraphReplay")
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/GraphReplay.lean", "tools/incremental.py", "tools/graph_checks.py",
               "tools/paired_graph.py", "tools/scaling.py")}
    require((work / entry).read_bytes() == inputs["lean/GraphReplay.lean"], "graph checker changed")
    flags = r0.compiler_flags(native.HOST)
    version = run("rustc", "-vV", limit=4096)
    driver = replay.identity(dict(inputs, parent=checker.encode("ascii"), rust=version))
    context = scope(driver)

    def preflight(files):
        with TemporaryDirectory(dir=work) as directory:
            crate = Path(directory)
            for name, raw in files.items():
                (crate / name).write_bytes(raw)
            output = crate / "lib.rmeta"
            run("rustc", *flags, "lib.rs", "-o", output, cwd=crate)
            require(output.is_file() and output.stat().st_size and
                    all((crate / name).read_bytes() == raw for name, raw in files.items()), "bad graph build")

    with phase("graph", context=graph_replay.digest(context), checker=driver):
        scenarios(original, context, graph_replay.worker(work, isolated), preflight)
    require(original == a4.read_crate(folder) and all((native.ROOT / k).read_bytes() == v for k, v in inputs.items()),
            "graph replay inputs changed")


def validate(observed):
    """Check both modes, measurements and the sequence of identities even in one sample."""
    def get(label):
        row = observed.get("graph" + label)
        require(type(row) is dict, "missing graph replay measurement")
        return row

    def valid_digest(value):
        return type(value) is str and re.fullmatch("[0-9a-f]{64}", value)

    require(valid_digest(get("").get("context")), "missing graph checker")
    phases = {f"graph.{label}{suffix}" for label in WORK
              for suffix in ("", ".invalidation", ".selective", ".full")}
    require(phases == {k for k in observed if k.startswith("graph.")}, "unexpected graph measurements")
    subjects, observations = {}, {}
    for label, required in WORK.items():
        name = "." + label
        case, setup = get(name), get(name + ".invalidation")
        subject = case.get("subject")
        require(valid_digest(subject) and setup.get("subject") == subject, "wrong graph scope")
        subjects[label] = subject
        stale = label == "stale"
        expected = dict(status="WITHHELD", reasons=[[PRIVATE[0], "KERNEL_REJECTED_IMAGE"]]) if stale else (
            dict(status="CHECKED", reasons=[]))
        trace = dict(rechecked=sorted(required), reused=sorted(set(ROOTS) - set(required)), refused=[])
        removed = label in {"remove", "stale", "repair", "detached"}
        require(canonical(setup) == canonical(dict(subject=subject, facts=7, edges=6 if removed else 7)),
                "wrong graph dimensions")
        for mode, keys in (("selective", required), ("full", ROOTS)):
            row = get(name + "." + mode)
            observation = row.get("observation")
            size = row.get("packet_bytes")
            submitted = sum(3 if key == PRIVATE[0] and not removed else 2 for key in keys)
            attempted = row.get("attempted")
            require(type(attempted) is list and (attempted == list(PRIVATE) if stale else
                    sorted(attempted) == sorted(keys)), "wrong kernel attempts")
            require(valid_digest(observation) and observation == observations.setdefault(label, observation)
                    and type(size) is int and (0 < size <= native.MAX_PACKET if keys else size == 0)
                    and canonical(row) == canonical(dict(selected=sorted(keys), reused=sorted(set(ROOTS) - set(keys)),
                        attempted=attempted, workers=int(bool(keys)), submitted=submitted, packet_bytes=size, subject=subject,
                        decision=expected, observation=observation)), "wrong graph work or decision")
        if stale:
            trace.update(refused=list(PRIVATE), reason="KERNEL_REJECTED_IMAGE")
        else:
            trace.update(observation=observations[label])
        require(case.get("trace") == trace, "wrong graph trace")
    for identities in (subjects, observations):
        require(len(set(identities.values())) == 6 and len({identities["seed_" + k] for k in EDITS}) == 1
                and identities["private"] == identities["fallback"] and identities["remove"] == identities["repair"],
                "unexpected graph history")
    paired_graph.validate(observed, ROOTS, edit, scope(get("").get("checker")))
