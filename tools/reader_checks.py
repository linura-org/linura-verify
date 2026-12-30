"""J10 comparison on generated files. No external evidence or producer runs here."""

from pathlib import Path
from tempfile import TemporaryDirectory

from tools import evidence, object_reader, reference_checks
from tools.repository import require


def reference(item):
    ref = item["ref"]
    return dict(ref, sha256=bytes(ref["sha256"]).decode("ascii"))


def variants(name, ids, objects, store):
    yield name, ids
    if name not in ("diamond", "decoded-complete"):
        return
    for i, index in enumerate(ids):
        item = objects[index]
        raw = bytes(item["raw"])
        ref = reference(item)
        if name == "decoded-complete" and ref["kind"] not in ("configuration", "mapping", "source"):
            continue
        for label, data in (("missing", None), ("short", raw[:-1]), ("long", raw + b"\0"),
                            ("changed", raw[:-1] + bytes([raw[-1] ^ 1]))):
            # The read result varies independently of the plan and decoder.
            source = None if data is None else store(ref, data)
            prefix = "" if name == "diamond" else "decoded-"
            yield f"{prefix}{label}-{i}", ids[:i] + [source] + ids[i + 1:]


def probes(suite, closures, store, work):
    objects = suite["objects"]
    for i, (name, case, expected) in enumerate(closures):
        request = suite["requests"][case["requestId"]]
        row = suite["checks"][request["recordId"]]
        records = tuple(bytes(suite["blobs"][index]) for index in
                        (request["rawId"], row["graphId"], row["bundleId"], row["decisionId"]))
        ids = [entry["objectId"] for entry in case["entries"]]
        refs = [reference(objects[index]) for index in ids]
        for ref in refs:
            evidence.shape(ref["sha256"], evidence.SCHEMA["$defs"]["ref"]["properties"]["sha256"])
        for label, sources in variants(name, ids, objects, store):
            with TemporaryDirectory(dir=work) as tmp:
                root = Path(tmp)
                for ref, source in zip(refs, sources, strict=True):
                    if source is not None:
                        (root / ref["sha256"]).write_bytes(bytes(objects[source]["raw"]))
                try:
                    result = object_reader.read_snapshot(root, records, refs)
                except ValueError:
                    require(expected is None or label != name, f"failed positive read: {label}")
                    verified = False
                else:
                    require(label == name, f"accepted damaged store: {label}")
                    require(result == tuple(bytes(objects[j]["raw"]) for j in ids), "changed snapshot")
                    verified = True
            # A sound snapshot can still fail J9. Compare both results so
            # that a premature refusal cannot pass as a graph rejection.
            outcome = dict(verified=verified, reference=reference_checks.literal(expected)
                           if verified and expected is not None else None)
            yield label, dict(closureId=i, sources=sources), outcome
