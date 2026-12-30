"""Diagnostic premise paths for validated R0 snapshots. Never read or authorize a live policy."""

import json

from tools import incremental, trust
from tools.evidence import canonical
from tools.repository import require

MAX_USES = 4096


def fact(meaning, state, edges=()):
    """Record the ordered role of each use."""
    return incremental.Fact(canonical(dict(meaning=meaning, state=state)), tuple(edges))


def describe(graph, roots):
    """Expand every ordered use, including both sides of a dependency diamond."""
    incremental.dependencies(graph)
    require(roots and len(set(roots)) == len(roots) and set(roots) <= graph.keys(), "missing trust root")
    facts, uses = {}, {root: [] for root in roots}
    count = 0

    def visit(root, name, path):
        nonlocal count
        count += 1
        require(count <= MAX_USES, "trust path limit")
        row = graph[name]
        if name not in facts:
            facts[name] = dict(json.loads(row.value), edges=[list(pair) for pair in row.edges])
        uses[root].append(dict(path=path, fact=name))
        for role, parent in row.edges:
            visit(root, parent, [*path, role])

    for root in roots:
        visit(root, root, [])
    require(facts.keys() == graph.keys(), "unreachable trust premise")
    return dict(facts=facts, uses=uses)


def compare(before, after):
    """Retain the actual old and new paths. A deleted edge can still affect an old root."""
    left, right = before["facts"], after["facts"]
    changes = {}
    for name in sorted(left.keys() | right.keys()):
        old, new = left.get(name), right.get(name)
        if old == new:
            continue
        if not old or not new:
            reasons = ["added" if new else "removed"]
        else:
            reasons = [k for k in ("meaning", "state", "edges") if old[k] != new[k]]
        changes[name] = dict(before=old, after=new, reasons=reasons)

    def affected(report, other):
        result = {}
        for root, uses in report["uses"].items():
            # A shared fact can survive an edge replacement. Retain the old
            # path to it even where the fact itself did not change.
            endpoints = {tuple(row["path"]): row["fact"] for row in other["uses"].get(root, ())}
            impacted = [row for row in uses if row["fact"] in changes
                        or endpoints.get(tuple(row["path"])) != row["fact"]]
            if impacted:
                result[root] = impacted
        return result

    return dict(changes=changes, before=affected(before, after), after=affected(after, before))


def inventory(snapshot, plan_id, policy=None):
    """Read only validated projections and the explicitly supplied, bound policy snapshot."""
    results = snapshot.get("evaluations")
    recorded = results is not None
    roots = tuple(sorted(snapshot["plans"]))
    first = snapshot["plans"][roots[0]]["request"]
    audit = results[roots[0]]["audit"] if recorded else None
    revoked = policy["revoked"] if policy else []
    checker = audit["checker"] if recorded else policy["checker"] if policy else None
    packet = audit["packet"] if recorded else None

    def identity(value, state):
        if value is None:
            return fact(None, "open")
        return fact(value, "revoked" if value in revoked else state)

    graph = {"checker": identity(checker, "assumed" if recorded else "supplied"),
             "packet": identity(packet, "recorded"),
             "plan": identity(plan_id, "recorded"),
             "scope": fact(dict(targets=first["targets"], semantics=first["semantics"],
                                registry=first["policy"], trust=first["trust"]), "recorded")}
    if policy is None:
        graph["policy"] = fact(None, "open")
    else:
        graph["policy"] = fact(dict(epoch=policy["epoch"], valid_from=policy["valid_from"], expires=policy["expires"],
                                    revoked=revoked, digest=trust.digest(canonical(policy))), "supplied")

    for entry in roots:
        item = snapshot["plans"][entry]
        links = [(name, name) for name in ("scope", "plan", "policy", "checker", "packet")]
        subject = entry + "/inputs"
        graph[subject] = fact({k: item["request"][k] for k in ("source", "mapping", "model", "contract")}, "recorded")
        links.append(("inputs", subject))
        audit = results[entry]["audit"] if recorded else None
        state = "discharged" if recorded else "open"
        for node in item["graph"]["nodes"]:
            label = node["claim"]
            name = entry + "/" + label
            edges = [(p, entry + "/" + p) for p in node["requires"]]
            for assumption in node["assumptions"]:
                key = "assumption/" + assumption
                graph[key] = (fact(audit["assumptions"][assumption], "assumed") if recorded
                              else fact(None, "open"))
                edges.append((assumption, key))
            graph[name] = fact(item["statements"][label]["field"], state, edges)
            links.append((label, name))
        # Replay audits the conjunction as a whole. Nothing in that audit
        # attributes a specific axiom to an individual field.
        axiom_key = entry + "/axioms"
        axioms = audit["root"]["axioms"] if recorded else None
        for axiom in axioms or ():
            graph["axiom/" + axiom] = fact(axiom, "assumed")
        graph[axiom_key] = fact(axioms, "recorded" if recorded else "open",
                                ((ax, "axiom/" + ax) for ax in axioms or ()))
        links.append(("axioms", axiom_key))
        graph[entry] = fact(item["statements"]["F"]["root"], state, links)
    return describe(graph, roots)
