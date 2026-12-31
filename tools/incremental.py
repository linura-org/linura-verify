"""Consumer-local differential replay. No serialized cache or admission interface."""

from dataclasses import dataclass
from graphlib import TopologicalSorter
from hashlib import sha256

from tools.repository import require

MAX_FACTS = 256
MAX_PREMISES = 64


@dataclass(frozen=True)
class Fact:
    """Exact local input and ordered (role, premise) edges, supplied by the consumer."""
    value: bytes
    edges: tuple = ()


def dependencies(graph):
    require(0 < len(graph) <= MAX_FACTS, "invalid dependency count")
    reverse = {key: set() for key in graph}
    order = TopologicalSorter()
    for key, fact in graph.items():
        require(type(key) is str and key and type(fact.value) is bytes and type(fact.edges) is tuple
                and len(fact.edges) <= MAX_PREMISES, "invalid fact")
        roles = set()
        order.add(key)
        for edge in fact.edges:
            require(type(edge) is tuple and len(edge) == 2, "invalid edge")
            role, parent = edge
            require(type(role) is str and role and role not in roles and parent in graph, "invalid premise")
            roles.add(role)
            reverse[parent].add(key)
            order.add(key, parent)
    return tuple(order.static_order()), reverse


def closure(changed, *indexes):
    pending = list(changed)
    seen = set(pending)
    while pending:
        key = pending.pop()
        for index in indexes:
            for caller in index.get(key, ()):
                if caller not in seen:
                    seen.add(caller)
                    pending.append(caller)
    return seen


def batches(inputs, links):
    """Contract mutually importing source files before building a strict Fact DAG.

    An import cycle is one indivisible input, never a cycle between proofs.
    Keep the complete internal edge list and every external edge in its value.
    """
    import json

    require(0 < len(inputs) <= MAX_FACTS and links.keys() == inputs.keys(), "invalid import inventory")
    for key, parents in links.items():
        require(type(key) is str and key and type(inputs[key]) is bytes and type(parents) is tuple
                and len(parents) <= MAX_PREMISES and all(p in inputs for p in parents), "invalid imports")
    reachable = {k: closure([k], links) for k in inputs}
    owner = {k: min(p for p in reachable[k] if k in reachable[p]) for k in inputs}
    groups = {}
    for key in sorted(inputs):
        groups.setdefault(owner[key], []).append(key)
    graph = {}
    for root, members in groups.items():
        rows = [(k, sha256(inputs[k]).hexdigest(), links[k]) for k in members]
        parents = sorted({owner[p] for k in members for p in links[k]} - {root})
        graph[root] = Fact(json.dumps(rows, separators=(",", ":")).encode(),
                           tuple((f"import/{i}", p) for i, p in enumerate(parents)))
    dependencies(graph)
    return graph, groups


class Refusal(Exception):
    """A definite negative control, distinct from worker failure or missing output."""

    def __init__(self, root, reason):
        super().__init__(root, reason)
        self.root, self.reason = root, reason


class Trial:
    """Keep one generation of checked roots only while the clean oracle agrees."""

    def __init__(self):
        self._graph = {}
        self._roots = {}
        self.index = None
        self.disabled = False
        self.disagreement = None

    def compare(self, graph, roots, evaluate, *, revoked=frozenset(), changing_roots=False):
        """evaluate runs the selected kernels and rebuilds the entire observation.

        The oracle receives no previous results and all mandatory roots. Only
        a work trace escapes. Errors, including interruption, discard the index.
        """
        previous, saved, hint = self._graph, self._roots, self.index
        self._graph, self._roots, self.index = {}, {}, None
        require(not self.disabled, "reuse disabled after disagreement")
        graph = dict(graph)
        order, index = dependencies(graph)
        require(roots and roots <= graph.keys(), "missing mandatory root")
        ordered = tuple(key for key in order if key in roots)
        revoked = frozenset(revoked)
        blocked = roots & closure(revoked, index)
        # The cold policy check propagates denials in forward order without an index.
        denied = set(revoked)
        for key in order:
            if any(parent in denied for _, parent in graph[key].edges):
                denied.add(key)
        if blocked != roots & denied:
            self.disabled = True
            self.disagreement = (blocked, roots & denied)
            raise ValueError("trust disagreement")
        if blocked:
            return dict(rechecked=[], reused=[], refused=sorted(blocked), reason="REVOKED")

        dirty = set(graph)
        if previous:
            _, old = dependencies(previous)
            complete = changing_roots is True and saved.keys() == previous.keys() and roots == graph.keys()
            if hint == old and (saved.keys() == roots or complete):
                changed = {key for key in graph.keys() | previous.keys() if graph.get(key) != previous.get(key)}
                dirty = closure(changed, old, index) | (roots - saved.keys())
        pending = tuple(key for key in ordered if key in dirty)
        reused = {key: saved[key] for key in ordered if key not in dirty}

        def observe(selected, prior):
            try:
                rows, observation = evaluate(selected, prior)
            except Refusal as exc:
                require(exc.root in roots and type(exc.reason) is str and exc.reason, "invalid refusal")
                return {}, (exc.root, exc.reason)
            require(rows.keys() == roots and type(observation) is bytes
                    and all(type(row) is bytes for row in rows.values()), "incomplete experiment")
            return rows.copy(), observation

        checked, result = observe(pending, reused.copy())
        clean, expected = observe(ordered, {})
        if checked != clean or result != expected or (checked and any(checked[k] != v for k, v in reused.items())):
            self.disabled = True
            self.disagreement = ((checked, result), (clean, expected))
            raise ValueError(f"replay disagreement for {pending}")
        if not checked:
            root, reason = result
            require(root in pending, "refusal outside the replay selection")
            return dict(rechecked=sorted(pending), reused=sorted(reused), refused=[root], reason=reason)
        self._graph, self._roots, self.index = graph, checked, index
        return dict(rechecked=sorted(pending), reused=sorted(reused), refused=[],
                    observation=sha256(result).hexdigest())
