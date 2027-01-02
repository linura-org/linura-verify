"""J16 lexical scope of every occurrence in a producer-free M0 proof DAG."""

from hashlib import sha256

from tools import proof_nodes, trust
from tools.evidence import canonical
from tools.repository import require

PHASE = "j.coverage.scope"


def analyze(term, edges):
    """Propagate the least available binder depth from all incoming uses.

    Graph validation supplies the complete ordered backward edges. The
    last operand of a binder is its body. Types and let values see only
    the current context. Never collapse the slots to a parent set.
    """
    require(len(term) == len(edges) and 0 < len(term) <= 32768, "invalid scope domain")
    depths = [None] * len(term)
    depths[-1] = 0
    bounds = binders = 0
    needs = [0] * len(term)
    for i in reversed(range(len(term))):
        node = term[i]
        tag = next(iter(node))
        require(depths[i] is not None, "detached scope node")
        if tag == "bound":
            index = node[tag]["index"]
            require(type(index) is int and 0 <= index < 512, "binder index")
            require(index < depths[i], "open proof")
            needs[i] = index + 1
            bounds += 1
        binder = tag in ("lam", "forallE", "letE")
        binders += binder
        for offset, j in enumerate(edges[i]):
            depth = depths[i] + int(binder and offset == len(edges[i])-1)
            depths[j] = depth if depths[j] is None else min(depths[j], depth)

    # Reconcile the entire Lean witness, including nodes whose bound
    # variables also occur on a deeper path. Compute demands bottom-up.
    for i, node in enumerate(term):
        tag = next(iter(node))
        for key in proof_nodes.SLOTS[tag][1]:
            j = node[tag][key]
            needs[i] = max(needs[i], needs[j] - int(key == "body"))
        require(needs[i] <= depths[i], "scope calculations disagree")
    return needs, [len(term), bounds, binders, max(needs)]


def project(terms, graph):
    tables, roots = [], []
    for term, (name, edges, _) in zip(terms, graph, strict=True):
        table, counts = analyze(term, edges)
        tables.append(table)
        roots.append([name, *counts])
    return tables, roots


def measure(nodes, tables, roots):
    data = dict(graph=nodes["binding"], packet=nodes["packet"], roots=roots,
                requirements=sha256(canonical(tables)).hexdigest())
    return data | {"binding": sha256(canonical(data)).hexdigest()}


def validate(observed):
    # The graph validator separately binds packet and byte count to cold replay.
    row, graph = observed.get(PHASE), observed.get(proof_nodes.PHASE)
    require(type(row) is dict and row.keys() == {"graph", "packet", "roots", "requirements", "binding"}
            and type(graph) is dict and trust.identity(row["graph"]) and row["graph"] == graph.get("binding")
            and trust.identity(row["packet"]) and row["packet"] == graph.get("packet")
            and trust.identity(row["requirements"]) and type(row["roots"]) is list
            and len(row["roots"]) == len(proof_nodes.ROOTS), "detached scope evidence")
    for counts, (name, size, _) in zip(row["roots"], graph["roots"], strict=True):
        require(type(counts) is list and len(counts) == 5 and counts[0] == name
                and all(type(n) is int and n >= 0 for n in counts[1:]), "invalid scope counts")
        _, total, bounds, binders, maximum = counts
        require(total == size and bounds + binders <= total and maximum <= min(binders, 511)
                and bool(bounds) == bool(maximum), "impossible scope counts")
    require(row["binding"] == sha256(canonical({k: v for k, v in row.items() if k != "binding"})).hexdigest(),
            "changed scope measurement")
