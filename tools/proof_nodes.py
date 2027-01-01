"""Reconcile all operand positions in the three checked M0 terms."""

from hashlib import sha256
import json

from tools import native, replay, storage, trust
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require, unique_object

PHASE = "j.coverage.nodes"
ROOTS = tuple(name for name, _, _ in replay.ROOTS)
# Projection indices and bound variables are not references to proof nodes.
SLOTS = {
    "bound": (("index",), ()), "sort": (("level",), ()),
    "const": (("name", "levels"), ()), "nat": (("value",), ()),
    "proj": (("name", "index"), ("structureId",)),
    "app": ((), ("fn", "arg")), "lam": ((), ("type", "body")),
    "forallE": ((), ("type", "body")), "letE": ((), ("type", "value", "body")),
}


def graph(term):
    """Traverse from the last node independently of the Lean parent certificate."""
    require(type(term) is list and 0 < len(term) <= 32768, "proof graph size")
    edges, parents = [], [None] * (len(term) - 1)
    for i, node in enumerate(term):
        require(type(node) is dict and len(node) == 1, "proof graph node")
        (tag, fields), = node.items()
        require(tag in SLOTS and type(fields) is dict, "unknown proof graph node")
        metadata, slots = SLOTS[tag]
        require(fields.keys() == set(metadata + slots), "unexpected proof node fields")
        row = [fields[key] for key in slots]
        for j in row:
            require(type(j) is int and 0 <= j < i, "non-backward proof edge")
            if parents[j] is None:
                parents[j] = i
        edges.append(row)
    todo, seen = [len(term) - 1], set()
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(edges[node])
    require(len(seen) == len(term), "detached proof node")
    return edges, parents


def project(packet):
    require(0 < len(packet) <= native.MAX_PACKET, "proof packet size")
    body = json.loads(packet, object_pairs_hook=unique_object)
    require(type(body) is dict and set(body) == {"format", "terms"} and body["format"] == "m0-proof-terms/1"
            and type(body["terms"]) is list and len(body["terms"]) == len(ROOTS), "proof graph roots")
    return [[root, *graph(term)] for root, term in zip(ROOTS, body["terms"], strict=True)]


def subject():
    names = ("lean/ProofData.lean", "lean/ProofReplay.lean", "lean/ProofNodes.lean",
             "lean/ProofNodesReplay.lean", "tools/proof_nodes.py")
    return replay.identity({name: (native.ROOT / name).read_bytes() for name in names})


def measure(packet, report):
    details = dict(subject=subject(), packet=sha256(packet).hexdigest(), proof_bytes=len(packet),
                   projection=sha256(canonical(report)).hexdigest(),
                   roots=[[name, len(edges), sum(map(len, edges))] for name, edges, _ in report])
    return details | {"binding": sha256(canonical(details)).hexdigest()}


def exercise(stage, build, checked, work, packet):
    expected = project(packet)
    details = measure(packet, expected)
    with phase(PHASE, **details):
        build("ProofNodes")
        stage("ProofNodesReplay")
        checked("ProofNodesReplay")
        raw = storage.read_regular(work / "inventory.json", native.MAX_PACKET, "proof graph")
        require(raw == canonical(expected), "proof graph disagreement")
        for module in ("ProofData", "ProofReplay", "ProofNodes", "ProofNodesReplay"):
            name = module + ".lean"
            require((work / name).read_bytes() == (native.ROOT / "lean" / name).read_bytes(),
                    "changed proof graph checker")
        require(native.read_packet(work / "proofs.json") == packet and subject() == details["subject"],
                "changed proof graph inputs")
    print("Proof graph coverage " + json.dumps(details, sort_keys=True), flush=True)


def validate(observed):
    row, cold = observed.get(PHASE), observed.get("m0.cold")
    require(type(row) is dict and set(row) == {"subject", "projection", "packet", "proof_bytes", "roots", "binding"}
            and row["subject"] == subject() and trust.identity(row["projection"])
            and type(cold) is dict and trust.identity(row["packet"]) and cold.get("packet") == row["packet"]
            and type(row["proof_bytes"]) is int and 0 < row["proof_bytes"] <= native.MAX_PACKET
            and cold.get("proof_bytes") == row["proof_bytes"]
            and type(row["roots"]) is list and len(row["roots"]) == len(ROOTS), "stale proof graph")
    for entry, name in zip(row["roots"], ROOTS, strict=True):
        require(type(entry) is list and len(entry) == 3 and entry[0] == name
                and all(type(k) is int for k in entry[1:]) and 1 <= entry[1] <= 32768
                and entry[1] - 1 <= entry[2] <= 3 * (entry[1] - 1), "invalid proof graph counts")
    require(row["binding"] == sha256(canonical({k: v for k, v in row.items() if k != "binding"})).hexdigest(),
            "changed proof graph measurement")
