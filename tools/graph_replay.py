"""One-generation differential checks for A4 root closures. No public admission path."""

from contextlib import ExitStack
from hashlib import sha256
import json
from time import monotonic_ns

from tools import a1, a4, incremental, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.incremental import Fact, Refusal
from tools.repository import require


def digest(raw):
    return sha256(raw).hexdigest()


def prepare(files, roots, context, images):
    """Resolve the entire crate. An image belongs to one root, never to its callers."""
    plan = a4.extract(files, roots)
    require(type(context) is bytes and context and images.keys() <= set(roots)
            and all(type(image) is bytes and 0 < len(image) <= native.MAX_PACKET for image in images.values()),
            "invalid replay scope")
    functions = plan["functions"]
    graph = {}
    for key, fact in a4.dependencies(functions).items():
        edges = tuple((role, "/" + parent) for role, parent in fact.edges)
        graph["/" + key] = Fact(fact.value, edges)
    # The extractor binds each declaration to its entire defining file.
    # Also retain files with only module declarations and the namespace.
    owners = {row["file"] for row in functions.values()}
    common = dict(profile=plan["profile"], roots=roots, paths=sorted(files), context=digest(context),
                  modules={k: v for k, v in plan["files"].items() if k not in owners})
    graph["@context"] = Fact(canonical(common))
    for root in roots:
        graph[root] = Fact(images.get(root, b""), (("scope", "@context"), ("definition", "/" + root)))
    subject = replay.identity(dict(context=context, crate=canonical(plan),
                                   images=canonical({k: digest(v) for k, v in images.items()})))
    return graph, plan, subject


def projection(plan, root):
    """Reindex a closed table locally so unrelated edits cannot renumber its calls."""
    names = [plan["order"][i] for i in plan["reachable"][root]]
    functions = {name: plan["functions"][name] for name in names}
    order, _ = incremental.dependencies(a4.dependencies(functions))
    require(order[-1] == root, "wrong closure root")
    indices = {name: i for i, name in enumerate(order)}
    crate = a4.Crate({})
    return [crate.encode(name, functions, indices) for name in order]


def audit(row, count):
    require(type(row) is dict and set(row) == {"entries", "axioms"}
            and type(row["entries"]) is int and row["entries"] == count
            and replay.allowed_axioms(row["axioms"]), "wrong A4 audit")


def worker(work, isolated):
    def run(packet, rejected):
        reason = None if rejected is None else f"graph table {rejected}: kernel rejected proof"
        return a1.replay_packet(work, isolated, "GraphReplay.lean", packet, reason)
    return run


def evaluate(plan, pending, rows, images, run, reject, details):
    """One restricted invocation. Every table is checked against a clean Lean environment."""
    if not pending:
        require(reject is None, "rejection bypassed")
        return
    tables = [projection(plan, name) for name in pending]
    batch = [[table, images[name].decode("utf-8") if name in images else None]
             for name, table in zip(pending, tables, strict=True)]
    packet = canonical(batch)
    require(0 < len(packet) <= native.MAX_PACKET, "oversized graph batch")
    details.update(submitted=sum(map(len, tables)), packet_bytes=len(packet), workers=1)
    rejection = pending.index(reject) if reject is not None else None
    # The worker stops at the first rejection. Its exact diagnostic names
    # the last attempted table even when no partial inventory is released.
    outputs = run(packet, rejection)
    stop = len(tables) if rejection is None else rejection + 1
    details["attempted"] = list(pending[:stop])
    if reject is not None:
        require(outputs is None, "unexpected successful replay")
        raise Refusal(reject, "KERNEL_REJECTED_IMAGE")
    require(type(outputs) is list and len(outputs) == len(pending), "incomplete graph inventory")
    for name, table, output in zip(pending, tables, outputs, strict=True):
        require(type(output) is dict and set(output) == {"image", "audit"}, "invalid graph output")
        audit(output["audit"], len(table))
        raw = output["image"]
        require(type(raw) is list and all(type(n) is int and 0 <= n < 256 for n in raw), "invalid image bytes")
        image = bytes(raw)
        header = "\n".join((a4.PROFILE, *(row[0] for row in table), "", "")).encode("ascii")
        require(image.startswith(header) and len(image) > len(header)
                and (name not in images or images[name] == image), "wrong graph image")
        rows[name] = canonical(dict(name=name, table=table, image=image.decode("utf-8"), audit=output["audit"]))


def compare(trial, label, files, roots, context, run, *, images=None, reject=None):
    """Compare two reconstructions. Include all preselection work in selective time."""
    calls, elapsed, accepted = [], {}, {}
    prefix = "graph." + label
    with phase(prefix) as summary, ExitStack() as invalidation:
        start = monotonic_ns()
        setup = invalidation.enter_context(phase(prefix + ".invalidation"))
        try:
            require(type(roots) in (tuple, list), "wrong root list")
            files, roots = dict(files), tuple(roots)
            images = {} if images is None else dict(images)
            graph, plan, subject = prepare(files, roots, context, images)
            require(reject is None or reject in images, "missing negative control")
        except BaseException:
            trial.index = None
            raise
        setup.update(subject=subject, facts=len(graph), edges=sum(len(f.edges) for f in graph.values()))

        def replay_roots(pending, rows):
            mode = "full" if calls else "selective"
            calls.append(mode)
            if mode == "selective":
                invalidation.close()
                elapsed["invalidation"] = monotonic_ns() - start
            begin = monotonic_ns()
            with phase(prefix + "." + mode, selected=sorted(pending), reused=sorted(rows),
                       workers=0, submitted=0, packet_bytes=0, attempted=[]) as details:
                if mode == "selective":
                    current, scope = plan, subject
                else:
                    _, current, scope = prepare(files, roots, context, images)
                    require(not rows and set(pending) == set(roots) and scope == subject, "wrong clean replay scope")
                details.update(subject=scope)
                try:
                    evaluate(current, pending, rows, images, run, reject, details)
                except Refusal as exc:
                    require(reject is not None and exc.root == reject and exc.reason == "KERNEL_REJECTED_IMAGE",
                            "unrecognized graph refusal")
                    decision = dict(status="WITHHELD", reasons=[[exc.root, exc.reason]])
                    result = canonical(dict(subject=scope, decision=decision))
                    failure = exc
                else:
                    decision = dict(status="CHECKED", reasons=[])
                    outputs = [json.loads(rows[root]) for root in roots]
                    result = canonical(dict(subject=scope, decision=decision, rows=outputs))
                    if mode == "full":
                        accepted.update({row["name"]: row["image"].encode("utf-8") for row in outputs})
                    failure = None
                details.update(decision=decision, observation=digest(result))
                elapsed[mode] = monotonic_ns() - begin
            # A matched refusal completes the measurement but never seeds reuse.
            if failure is not None:
                raise failure
            return rows, result

        trace = trial.compare(graph, frozenset(roots), replay_roots)
        require(calls == ["selective", "full"], "missing graph replay")
        summary.update(subject=subject, trace=trace)
    selective = elapsed["invalidation"] + elapsed["selective"]
    cost = dict(**elapsed, selective_total=selective, regression=selective > elapsed["full"])
    return trace, accepted, cost
