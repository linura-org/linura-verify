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
    for i in reversed(range(len(term))):
        node = term[i]
        tag = next(iter(node))
        require(depths[i] is not None, "detached scope node")
        if tag == "bound":
            index = node[tag]["index"]
            require(type(index) is int and 0 <= index < 512, "binder index")
            require(index < depths[i], "open proof")
            bounds += 1
        binder = tag in ("lam", "forallE", "letE")
        binders += binder
        for offset, j in enumerate(edges[i]):
            depth = depths[i] + int(binder and offset == len(edges[i])-1)
            depths[j] = depth if depths[j] is None else min(depths[j], depth)

    # Reconcile the entire Lean witness, including nodes whose bound
    # variables also occur on a deeper path. Compute demands bottom-up.
    needs = requirements(term)
    require(all(n <= d for n, d in zip(needs, depths, strict=True)), "scope calculations disagree")
    return needs, [len(term), bounds, binders, max(needs)]


def requirements(term):
    """Compute demands without assuming that the graph is closed."""
    needs = [0] * len(term)
    for i, node in enumerate(term):
        tag = next(iter(node))
        if tag == "bound":
            index = node[tag]["index"]
            require(type(index) is int and 0 <= index < 512, "binder index")
            needs[i] = index + 1
        for key in proof_nodes.SLOTS[tag][1]:
            j = node[tag][key]
            needs[i] = max(needs[i], needs[j] - int(key == "body"))
    return needs


def fingerprint(roots, digest):
    return sha256(canonical([roots, digest])).hexdigest()


def inventory(terms):
    """Bind the graph row to the packet, independently of the scope report."""
    tables, roots = [], []
    for name, term in zip(proof_nodes.ROOTS, terms, strict=True):
        tables.append(requirements(term))
        indices = [node["bound"]["index"] + 1 for node in term if "bound" in node]
        binders = sum("lam" in node or "forallE" in node or "letE" in node for node in term)
        roots.append([name, len(term), len(indices), binders, max(indices, default=0)])
    return fingerprint(roots, sha256(canonical(tables)).hexdigest())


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
            and type(graph.get("roots")) is list
            and len(row["roots"]) == len(graph["roots"]) == len(proof_nodes.ROOTS), "detached scope evidence")
    for counts, entry, name in zip(row["roots"], graph["roots"], proof_nodes.ROOTS, strict=True):
        require(type(entry) is list and len(entry) == 3 and entry[0] == name
                and all(type(n) is int for n in entry[1:]), "invalid scope graph")
        _, size, edges = entry
        require(type(counts) is list and len(counts) == 5 and counts[0] == name
                and all(type(n) is int and n >= 0 for n in counts[1:]), "invalid scope counts")
        _, total, bounds, binders, maximum = counts
        # Each binder contributes two or three edges. A variable contributes none.
        # Every nonempty backward graph also needs at least one leaf.
        require(total == size and max(1, bounds) + binders <= total and maximum <= min(binders, 511)
                and 2 * binders <= edges <= 2 * (total - max(1, bounds)) + binders
                and bool(bounds) == bool(maximum), "impossible scope counts")
    require(graph.get("scope") == fingerprint(row["roots"], row["requirements"]),
            "scope disagrees with proof graph")
    require(row["binding"] == sha256(canonical({k: v for k, v in row.items() if k != "binding"})).hexdigest(),
            "changed scope measurement")
