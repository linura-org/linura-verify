"""J11 development comparison. Derive requirements without inspecting the submitted graph."""

from tools import evidence, object_checks, reader_checks


def selection(request, projected):
    statements = object_checks.projections(request) if projected else None
    rows = []
    for row in evidence.obligations(request):
        raw = (evidence.canonical(statements[evidence.key(row)]) if projected
               else object_checks.sample_bytes("statement", row["claim"]))
        rows.append(dict(target=row["target"], claim=row["claim"], assumptions=row["assumptions"],
                         premises=row["requires"], statement=list(raw)))
    return dict(request=list(evidence.canonical(request)), rows=rows)


def matches(plan, request, graph, snapshot):
    """Compare named obligations with the actual verified objects, in graph order."""
    if bytes(plan["request"]) != request or len(plan["rows"]) != len(graph["nodes"]):
        return False
    for row, node in zip(plan["rows"], graph["nodes"], strict=True):
        if (evidence.key(row) != evidence.key(node) or row["assumptions"] != node["assumptions"]
                or row["premises"] != node["requires"]
                or bytes(row["statement"]) != snapshot.get(evidence.canonical(node["statement"]))):
            return False
    return True


def variants(name, plan):
    yield name, plan
    if name not in ("flat-roots-63", "flat-both", "flat-wide", "flat-model"):
        return
    rows = plan["rows"]
    yield f"{name}-request", dict(plan, request=plan["request"] + [10])
    for label, changed in (("missing", rows[:-1]), ("extra", rows + rows[:1]),
                           ("duplicate", rows[:1] + rows[:-1]), ("reverse", rows[::-1])):
        yield f"{name}-{label}", dict(plan, rows=changed)
    for i in (0, len(rows) // 2, len(rows) - 1):
        row = rows[i]
        raw = row["statement"]
        for field, value in (("claim", "X"), ("target", "other"), ("assumptions", []),
                             ("premises", ["X"]), ("statement", raw[:-1] + [raw[-1] ^ 1])):
            changed = rows[:i] + [row | {field: value}] + rows[i + 1:]
            yield f"{name}-{field}-{i}", dict(plan, rows=changed)


def probes(suite, reads, store):
    plans, choices = {}, {}
    blobs = {bytes(raw): i for i, raw in enumerate(suite["blobs"])}
    suite.update(plans=[], choices=[])
    for index, (name, trial, outcome) in enumerate(reads):
        closure = suite["closures"][trial["closureId"]]
        req = suite["requests"][closure["requestId"]]
        raw = bytes(suite["blobs"][req["rawId"]])
        graph = evidence.decode(bytes(suite["blobs"][suite["checks"][req["recordId"]]["graphId"]]))
        plan = selection(evidence.decode(raw), name.startswith("flat-projection-"))
        snapshot = {}
        if outcome["verified"]:
            for source in trial["sources"]:
                item = suite["objects"][source]
                snapshot[evidence.canonical(reader_checks.reference(item))] = bytes(item["raw"])
        for label, expected in variants(name, plan):
            key = evidence.canonical(expected)
            if key not in plans:
                plans[key] = len(suite["plans"])
                request_id = store(suite["blobs"], blobs, bytes(expected["request"]), expected["request"])
                rows = [store(suite["choices"], choices, evidence.canonical(v), v) for v in expected["rows"]]
                suite["plans"].append(dict(rawId=request_id, rows=rows))
            result = outcome["reference"] if matches(expected, raw, graph, snapshot) else None
            yield label, dict(readId=index, planId=plans[key]), dict(reference=result)
