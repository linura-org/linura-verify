"""J8 development inventory. Derive direct references from decoded v1 records."""

from tools import evidence, identity_checks, reference_checks, source_decision
from tools.repository import read_json, require

CHECKER_BYTES = b"simulated J1 checker"
ORIGIN_BYTES = b"J1 regression"


def payload(index):
    return f"fixture/{index}".encode("ascii")


def sample_bytes(kind, label=""):
    return f"sample/{kind}/{label}\n".encode("ascii")


def formula(entry):
    root = evidence.ROOT
    contract = read_json(root / "contracts/arithmetic-v1.json", integer_only=True)
    return dict(profile=contract["profile"], spec=f"Fixtures.{entry}",
                witnesses=contract["models"][entry]["witnesses"],
                cases=source_decision.cases(root / "contracts/source-cases.json",
                                            evidence.REGISTRY["functions"])[entry])


def stale_formula(entry):
    """A well-formed earlier contract that differs by one expected result."""
    current = formula(entry)
    first, *rest = current["cases"]
    return dict(current, cases=[[*first[:2], first[2] ^ 1], *rest])


def projections(request):
    """Use the R0 planner's actual projection layout on simulated J1 inputs."""
    entry = request["entry"]
    contract = formula(entry)
    req = evidence.record_ref("request", request)
    return {evidence.key(row): source_decision.projection(entry, req, row, contract)
            for row in evidence.obligations(request)}


def projection_variants(request):
    expected = projections(request)
    yield "original", expected
    first, second = (t["target"] for t in request["targets"])
    bridge, function = (first, "B"), (second, "F")
    yield "reversed", expected | {bridge: dict(expected[bridge], direction="model-to-source")}
    yield "weaker", expected | {function: dict(expected[function], field="model.safe")}
    yield "assumptions", expected | {bridge: dict(expected[bridge], assumptions=["kernel"])}
    yield "premises", expected | {function: dict(expected[function], requires=["S"])}
    yield "claim", expected | {function: dict(expected[function], claim="S")}
    yield "request", expected | {bridge: dict(expected[bridge], request="0" * 64)}
    yield "swapped", expected | {bridge: expected[second, "B"], (second, "B"): expected[bridge]}


def fixture_bytes(request, graph):
    """Recover the original test data independently of the typed Lean projection."""
    yield "checker", CHECKER_BYTES
    yield "origin", ORIGIN_BYTES
    for i in range(8):
        yield "proof", payload(i)
    for node in graph["nodes"]:
        yield "statement", sample_bytes("statement", node["claim"])
    for target in request["targets"]:
        yield "configuration", target["target"].encode("ascii")
    for kind in ("configuration", "model", "source", "mapping", "semantics",
                 "contract", "policy", "trust", "coverage", "audit"):
        yield kind, sample_bytes(kind)


def variants(name, bindings):
    yield name, bindings
    if name in ("both", "eight", "wide"):
        kind = "proof" if name == "eight" else "configuration"
        last = max(i for i, (ref, _) in enumerate(bindings) if ref["kind"] == kind)
        yield f"{name}-missing-{kind}", bindings[:last] + bindings[last + 1:]
    if name != "roots-63":
        return
    yield "reordered", bindings[::-1]
    for i, (ref, raw) in enumerate(bindings):
        before, after = bindings[:i], bindings[i + 1:]
        label = f"{i}-{ref['kind']}"
        yield f"missing-{label}", before + after
        changed = bytes([raw[0] ^ 1]) + raw[1:]
        yield f"changed-{label}", before + [(ref, changed)] + after
    ref, raw = bindings[0]
    yield "duplicate", bindings + bindings[:1]
    yield "conflict", bindings + [(dict(ref, bytes=len(raw) + 1), raw + b"\0")]
    yield "truncated", [(ref, raw[:-1])] + bindings[1:]
    yield "revision", [(dict(ref, revision=2), raw)] + bindings[1:]
    other = (evidence.reference("witness", raw), raw)
    yield "wrong-kind", [other] + bindings[1:]
    yield "undeclared", bindings + [other]


def probes(checks, trials, configuration=None):
    for i, (name, trial, result) in enumerate(trials):
        if result["identity"] is None and name not in ("digest-request", "revoked", "v1"):
            continue
        packet = checks[trial["recordId"]][1]["packet"]
        records = [evidence.decode(bytes(data)) for data in (trial["raw"], *packet.values())]
        request, graph, _, decision = records
        metadata = {record["kind"] for record in records}
        direct = {evidence.canonical(ref): ref for ref in evidence.references(records)
                  if ref["kind"] not in metadata}
        local = {evidence.canonical(evidence.reference(kind, raw)): raw
                 for kind, raw in fixture_bytes(request, graph)}
        if name == "indexed" and configuration is not None:
            local[evidence.canonical(evidence.reference("configuration", configuration))] = configuration
        if name.startswith("projection-"):
            for build in (formula, stale_formula):
                raw = evidence.canonical(build(request["entry"]))
                local[evidence.canonical(evidence.reference("contract", raw))] = raw
            for _, statements in projection_variants(request):
                for value in statements.values():
                    raw = evidence.canonical(value)
                    local[evidence.canonical(evidence.reference("statement", raw))] = raw
        bindings = [(ref, local[key]) for key, ref in direct.items()]
        expected = evidence.record_ref("decision", decision)
        evidence.check_inventory(evidence.references([expected, *records]))
        for label, supplied in variants(name, bindings):
            actual = {evidence.canonical(evidence.reference(ref["kind"], raw)): ref
                      for ref, raw in supplied}
            valid = len(actual) == len(supplied) and actual == direct
            ok = valid and result["identity"] is not None
            yield label, (i, supplied), expected if ok else None


def extend(suite, probes):
    """Share exact inputs across cases. Never send the oracle's verdict to Lean."""
    objects, resolutions, indices = [], [], {}
    def store(ref, raw):
        key = evidence.canonical(ref), raw
        if key not in indices:
            indices[key] = len(objects)
            objects.append(dict(ref=reference_checks.literal(ref), raw=list(raw),
                                **identity_checks.answer(ref["kind"], raw)))
        return indices[key]

    for i, (_, (request_id, supplied), _) in enumerate(probes):
        ids = [store(ref, raw) for ref, raw in supplied]
        resolutions.append(dict(caseId=i, requestId=request_id, objectIds=ids))
    require(objects and resolutions, "missing J8 inputs")
    suite.update(objects=objects, resolutions=resolutions)
    return store
