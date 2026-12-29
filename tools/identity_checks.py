"""J7 development checks for v1 record identities. No producer input."""

from hashlib import sha256

from tools import evidence, reference_checks
from tools.repository import require


def decision(case, raw, accepted):
    """Independently reconstruct the three required references before returning a fourth."""
    if not accepted:
        return None
    packet = case["packet"]
    for kind, data in (("request", raw), ("graph", packet["graph"]), ("bundle", packet["bundle"])):
        actual = evidence.reference(kind, bytes(data))
        if reference_checks.literal(actual) != case["batch"]["expected"][kind]:
            return None
    return reference_checks.literal(evidence.reference("decision", bytes(packet["decision"])))


def hashes(blobs, rows, requests, store_bytes):
    """Index SHA-256 answers by complete framed input, independently of the batch."""
    keys = {("request", item["rawId"]) for item in requests}
    keys.update((kind, row[f"{kind}Id"]) for row in rows for kind in ("graph", "bundle", "decision"))
    # Exercise framing on identical binary bytes across kinds, independently
    # of JSON validity. Include NUL, LF and the transition to more digits.
    for size in (1, 9, 10, 99, 100, 999, 1000):
        index = store_bytes([i % 256 for i in range(size)])
        keys.update((kind, index) for kind in ("request", "graph", "bundle", "decision"))
    for kind, index in sorted(keys):
        data = bytes(blobs[index])
        require(0 < len(data) <= evidence.MAX_RECORD, "invalid hash fixture size")
        yield dict(kind=kind, rawId=index, **answer(kind, data))


def answer(kind, data):
    header = f"linura-verify\0{kind}\0{1}\0{len(data)}\0".encode("ascii")
    digest = sha256(header + data).hexdigest().encode("ascii")
    return dict(header=list(header), digest=list(digest))


def probes(suite):
    """Use the existing reference constructor as the comparison oracle."""
    for item in suite["hashes"]:
        kind, index = item["kind"], item["rawId"]
        ref = evidence.reference(kind, bytes(suite["blobs"][index]))
        yield f"{kind}-{index}", item, ref
