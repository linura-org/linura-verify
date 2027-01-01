"""Contract static Python import cycles for compile-only diagnostics, outside the proof consumer."""

from hashlib import sha256
import json

from tools import incremental
from tools.repository import require

MAX_SOURCES = 1024


class Limit(ValueError):
    """A known resource bound requires complete comparison without an index."""


def _owners(links):
    # Kosaraju's two passes without recursion or a per-source reachability table.
    # Record finishing order, including roots in disconnected subgraphs.
    reverse = {key: [] for key in links}
    for child, parents in links.items():
        for parent in parents:
            reverse[parent].append(child)
    order = []
    visited = set()
    for root in links:
        if root in visited:
            continue
        visited.add(root)
        stack = [(root, iter(links[root]))]
        while stack:
            key, parents = stack[-1]
            parent = next(parents, None)
            if parent is None:
                order.append(key)
                stack.pop()
            elif parent not in visited:
                visited.add(parent)
                stack.append((parent, iter(links[parent])))

    # In decreasing finish order a reverse walk can only add the rest of the
    # current component. Name it by path so traversal order cannot change a Fact.
    owner = {}
    visited.clear()
    for root in reversed(order):
        if root in visited:
            continue
        members = []
        pending = [root]
        visited.add(root)
        while pending:
            key = pending.pop()
            members.append(key)
            for child in reverse[key]:
                if child not in visited:
                    visited.add(child)
                    pending.append(child)
        representative = min(members)
        for key in members:
            owner[key] = representative
    require(owner.keys() == links.keys(), "incomplete component assignment")
    return owner


def batches(inputs, links):
    """Bind every ordered import, including duplicates and edges within an atomic component."""
    require(inputs and links.keys() == inputs.keys(), "invalid import inventory")
    if len(inputs) > MAX_SOURCES:
        raise Limit("source-count")
    for key, parents in links.items():
        require(type(key) is str and key and type(inputs[key]) is bytes and type(parents) is tuple,
                "invalid import source")
        if len(parents) > incremental.MAX_PREMISES:
            raise Limit("source-imports")
        require(all(type(parent) is str and parent in inputs for parent in parents), "invalid imports")

    owner = _owners(links)
    groups = {}
    for key in sorted(inputs):
        groups.setdefault(owner[key], []).append(key)
    if len(groups) > incremental.MAX_FACTS:
        raise Limit("component-count")
    graph = {}
    for root, members in groups.items():
        rows = [(k, sha256(inputs[k]).hexdigest(), links[k]) for k in members]
        parents = sorted({owner[p] for k in members for p in links[k]} - {root})
        if len(parents) > incremental.MAX_PREMISES:
            raise Limit("component-imports")
        graph[root] = incremental.Fact(json.dumps(rows, separators=(",", ":")).encode(),
                                      tuple((f"import/{i}", p) for i, p in enumerate(parents)))
    incremental.dependencies(graph)
    return graph, groups
