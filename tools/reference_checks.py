"""J3 development probes for embedded v1 references. Never invoked by public replay."""

import json

from tools import evidence
from tools.evidence import canonical
from tools.repository import require, unique_object


def fragment(ref):
    # Only the containing record owns a final LF.
    return canonical(ref)[:-1]


def carriers(records):
    """Keep the original enclosing record so Python enforces field-specific constraints."""
    seen = set()
    for record in records:
        data = canonical(record)
        for index, ref in enumerate(evidence.references(record)):
            kind = ref["kind"]
            if kind not in seen:
                seen.add(kind)
                before, match, after = data.partition(fragment(ref))
                require(match, "missing reference in carrier")
                yield ref, index, before, after
    kinds = set(evidence.SCHEMA["$defs"]["ref"]["properties"]["kind"]["enum"])
    # The top-level decision has no incoming edge in the four records.
    require(seen == kinds - {"decision"}, "incomplete reference coverage")


def variants(ref):
    kind = ref["kind"]
    limit = evidence.MAX_RECORD if kind in ("request", "graph", "bundle") else evidence.MAX_OBJECT
    for size in (0, 1, limit, limit + 1):
        yield f"size-{size}", fragment(dict(ref, bytes=size))
    yield "original", fragment(ref)
    # Crossing a power of ten moves every field after the byte count.
    for width in range(1, len(str(limit))):
        power = 10 ** width
        for size in (power - 1, power, power + 1):
            if size <= limit and size not in (ref["bytes"], limit):
                yield f"decimal-{size}", fragment(dict(ref, bytes=size))
    yield "revision", fragment(dict(ref, revision=2))
    yield "wrong-role", fragment(dict(ref, kind="model" if kind != "model" else "audit"))
    if kind == "model":
        short = fragment(dict(ref, bytes=1))
        yield "duplicate", short.replace(b"{", b'{"bytes":1,')
        yield "unknown", short.replace(b"{", b'{"a":0,')
        yield "extra-lf", short + b"\n"
        yield "space", short.replace(b":", b": ", 1)
        yield "escaped", short.replace(b"model", br"\u006dodel")
        yield "long-digest", short[:-2] + b'0"}'
    if kind != "configuration":
        return

    # The longest valid reference. Exercise every truncated prefix and
    # every possible byte at a digest position, including non-UTF-8 input.
    full = fragment(dict(ref, bytes=limit, sha256="0" * 64))
    for cut in range(len(full)):
        yield f"prefix-{cut}", full[:cut]
    for byte in range(256):
        yield f"digest-{byte}", full[:-3] + bytes([byte]) + full[-2:]
    yield "over-width", full + b" "
    yield "short-digest", full[:-3] + full[-2:]
    yield "reordered", full.replace(b'"bytes":16777216,"kind":"configuration"',
                                    b'"kind":"configuration","bytes":16777216')
    for token in (b"01", b"-0", b"1.0", b"1e0", b"true", b"null", b"999999999"):
        yield f"number-{token.decode()}", full.replace(b"16777216", token)


def probes(records):
    for ref, index, before, after in carriers(records):
        kind = ref["kind"]
        role = "payload" if kind in ("proof", "witness") else kind
        for label, raw in variants(ref):
            try:
                record = evidence.decode(before + raw + after)
            except ValueError:
                expected = None
            else:
                expected = list(evidence.references(record))[index]
                require(fragment(expected) == raw, "reference escaped its field")
            yield f"{kind}-{label}", dict(role=role, raw=list(raw)), expected


def request_intent(request):
    """Only the consumer's variable fields. Lean supplies the fixed v1 literals."""
    result = dict(entry=request["entry"], profile=request["profile"])
    for field in ("contract", "model", "policy", "semantics", "trust", "source", "mapping"):
        result[field] = literal(request[field]) if field in request else None
    result["targets"] = [dict(target=t["target"], configuration=literal(t["configuration"]))
                         for t in request["targets"]]
    return result


def literal(ref):
    return dict(ref, sha256=list(ref["sha256"].encode("ascii")))


def compare(probes, lines, *, stage="J3"):
    rows = [(name, data, dict(reference=literal(ref) if ref is not None else None))
            for name, data, ref in probes]
    compare_fields(rows, lines, stage=stage)


def compare_fields(probes, lines, *, stage):
    require(len(lines) == len(probes), f"incomplete {stage} output")
    for index, ((name, _, expected), line) in enumerate(zip(probes, lines, strict=True)):
        actual = json.loads(line, object_pairs_hook=unique_object)
        require(canonical(actual) == canonical(dict(caseId=index, **expected)),
                f"reference disagreement: {name}")


def wire(batch):
    return {name: list(fragment(ref)) for name, ref in batch["observed"].items()}


def controls(batch):
    """Leave the accepted typed batch untouched and change only one reported byte slice."""
    links = wire(batch)
    for key, raw in links.items():
        ref = batch["observed"][key]
        changed = fragment(dict(ref, bytes=ref["bytes"] + 1))
        yield f"{key}-length", links | {key: list(changed)}
        yield f"{key}-truncated", links | {key: raw[:-1]}
