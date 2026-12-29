"""J9 development certificates. The simulated decoder is independent of the proposed edges."""

from graphlib import TopologicalSorter

from tools import evidence, reference_checks
from tools.repository import require

METADATA = {"request", "graph", "bundle", "decision"}


def binding(kind, raw):
    return evidence.reference(kind, raw), raw


def accepts(roots, entries, answers, records):
    """Walk consumer answers from the roots and check the order independently."""
    levels = {}
    edges = {}
    lengths = list(records)
    kinds = set(evidence.SCHEMA["$defs"]["ref"]["properties"]["kind"]["enum"]) - METADATA
    for (ref, raw), proposed, level in entries:
        kind = ref["kind"]
        key = evidence.canonical(ref)
        if key in edges or kind not in kinds or evidence.reference(kind, raw) != ref:
            return False
        decoded = answers.get((kind, raw))
        if decoded is None or proposed != decoded:
            return False
        levels[key] = level
        edges[key] = list(map(evidence.canonical, decoded))
        lengths.append(ref)
    try:
        evidence.check_inventory(lengths)
        tuple(TopologicalSorter(edges).static_order())
    except ValueError:
        return False
    pending = list(map(evidence.canonical, roots))
    seen = set()
    while pending:
        parent = pending.pop()
        if parent in seen:
            continue
        if parent not in edges:
            return False
        seen.add(parent)
        for child in edges[parent]:
            if child not in levels or levels[child] <= levels[parent]:
                return False
            pending.append(child)
    return seen == edges.keys()


def variants(direct):
    """A diamond with a shared binary leaf, plus one change at a time."""
    root = next(ref for ref, _ in direct if ref["kind"] == "proof")
    left = binding("proof", b"left")
    right = binding("proof", b"right")
    leaf = binding("model", b"\0\xff\n")
    shared = [leaf[0]]
    rows = [(obj, [left[0], right[0]] if obj[0] == root else [], 0) for obj in direct]
    rows += [(left, shared, 1), (right, shared, 1), (leaf, [], 2)]

    def answers(items):
        return {(ref["kind"], raw): deps for (ref, raw), deps, _ in items}

    def change(obj, deps):
        return [(x, deps if x == obj else ds, n) for x, ds, n in rows]

    table = answers(rows)
    yield "diamond", rows, table
    yield "reverse", rows[::-1], table
    for label, obj in (("left", left), ("right", right), ("leaf", leaf)):
        yield f"missing-{label}", [row for row in rows if row[0] != obj], table
        yield f"undecoded-{label}", rows, {k: v for k, v in table.items() if k != (obj[0]["kind"], obj[1])}
    yield "duplicate", rows + rows[-1:], table
    yield "wrong-level", rows[:-1] + [(leaf, [], 1)], table
    altered = rows[:-1] + [((leaf[0], b"\0\xfe\n"), [], 2)]
    yield "stale-leaf", altered, answers(altered)
    yield "unreported-import", rows, table | {("model", leaf[1]): [root]}
    yield "hidden-edge", change(left, []), table
    yield "swapped-edge", change(left, [right[0]]), table
    yield "invented-edge", change(left, shared * 2), table
    yield "wrong-decoder-kind", rows, {("proof" if k == "model" and raw == leaf[1] else k, raw): ds
                                      for (k, raw), ds in table.items()}
    for label, obj, deps in (("self", leaf, shared), ("cycle", leaf, [left[0]]),
                             ("back-to-root", leaf, [root]), ("repeated", left, shared * 2),
                             ("wrong-length", left, [dict(leaf[0], bytes=2)])):
        variant = change(obj, deps)
        yield label, variant, answers(variant)
    other_role = binding("witness", leaf[1])
    same_bytes = change(leaf, [other_role[0]]) + [(other_role, [], 3)]
    yield "same-bytes", same_bytes, answers(same_bytes)
    for kind in ("model", "request", "graph", "bundle", "decision", "unknown", "witness"):
        other = binding(kind, b"additional")
        more = rows + [(other, [], 3)]
        if kind != "model":
            more = change(leaf, [other[0]]) + [more[-1]]
        yield f"extra-{kind}", more, answers(more)


def probes(objects, trials, checks, store):
    def encode(rows, answers):
        entries = [dict(objectId=store(*obj), deps=list(map(reference_checks.literal, deps)), level=level)
                   for obj, deps, level in rows]
        table = [dict(objectId=store(*binding(kind, raw)), deps=list(map(reference_checks.literal, deps)))
                 for (kind, raw), deps in answers.items()]
        return dict(entries=entries, decoder=table)

    for name, (request_id, direct), expected in objects:
        flat = [(obj, [], 0) for obj in direct]
        answers = {(ref["kind"], raw): [] for ref, raw in direct}
        yield f"flat-{name}", dict(requestId=request_id, **encode(flat, answers)), expected
        if name != "roots-63":
            continue
        require(expected is not None, "missing closure control")
        trial = trials[request_id][1]
        packet = checks[trial["recordId"]][1]["packet"]
        records = [evidence.reference(k, bytes(data)) for k, data in dict(packet, request=trial["raw"]).items()]
        for label, rows, table in variants(direct):
            ok = accepts([ref for ref, _ in direct], rows, table, records)
            yield label, dict(requestId=request_id, **encode(rows, table)), expected if ok else None
