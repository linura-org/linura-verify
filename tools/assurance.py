"""J1–J15 development comparisons only. The Lean result cannot authorize a request."""

from copy import deepcopy
from graphlib import TopologicalSorter
import json
from pathlib import Path
import subprocess

from tools import closure_checks, evidence, identity_checks, object_checks, reader_checks, reference_checks
from tools import construction_checks, decoder_checks, statement_checks, trust
from tools.evidence import canonical, reference
from tools.repository import require, unique_object

ROOT = Path(__file__).resolve().parents[1]
CHECKER = reference("checker", object_checks.CHECKER_BYTES)
ORIGIN = reference("origin", object_checks.ORIGIN_BYTES)
ISSUES = ("POLICY_VIOLATION", "REVOKED_CHECKER", "STALE_TRUST", "UNSUPPORTED_SCOPE")


def vectors():
    base = ROOT / "contracts/vectors/v1"
    return tuple(evidence.decode((base / f"{k}.json").read_bytes()) for k in ("request", "graph", "bundle", "decision"))


def key(row):
    return dict(target=row["target"], claim=row["claim"])


def goal(row):
    return dict(key=key(row), statement=row["statement"],
                assumptions=row["assumptions"], deps=row["requires"])


def project(records, approved, revoked=()):
    """Project a decoded, positionally aligned test case. Never decode producer input here."""
    request, graph, bundle, decision = records
    expected = list(evidence.obligations(request))
    targets = [item["target"] for item in request["targets"]]
    deps = {item["claim"]: item["requires"] for item in expected if item["target"] == targets[0]}
    required = [goal(dict(row, statement=approved[evidence.key(row)])) for row in expected]
    rows = []
    for node, submitted, found in zip(graph["nodes"], bundle["submissions"], decision["findings"], strict=True):
        candidates = submitted["candidates"]
        results = [dict(used=deepcopy(c), code=code) for c, code in zip(candidates, found["outcomes"], strict=True)]
        rows.append(dict(goal=goal(node), submission=key(submitted), finding=key(found),
                         candidates=candidates, results=results))
    # Keep the independently recomputed identities separate from reported links.
    links = {item["kind"]: reference(item["kind"], canonical(item)) for item in records[:3]}
    observed = {kind: decision[kind] for kind in links}
    observed.update(graphRequest=graph["request"], bundleRequest=bundle["request"], bundleGraph=bundle["graph"])
    return dict(targets=targets, claims=list(deps), required=deepcopy(required),
                order=list(TopologicalSorter(deps).static_order()), expected=links, observed=observed,
                approved=[deepcopy(CHECKER)], revoked=list(revoked), rows=rows, issues=decision["issues"])


def set_outcomes(records, index, codes):
    _, _, bundle, decision = records
    row = decision["findings"][index]
    row.update(outcomes=codes, reasons=evidence.reasons(row["claim"], codes))
    candidates = []
    for i, code in enumerate(codes):
        kind = "witness" if code == "COUNTEREXAMPLE" else "proof"
        candidates.append(dict(checker=CHECKER, origin=ORIGIN, payload=reference(kind, object_checks.payload(i))))
    bundle["submissions"][index]["candidates"] = candidates


def relink(records, start=0):
    """Recompute downstream references in request, graph, bundle, decision order."""
    for index in range(start, len(records) - 1):
        record = records[index]
        ref = reference(record["kind"], canonical(record))
        for child in records[index + 1:]:
            child[record["kind"]] = ref


def mutations(ref):
    """Change exactly one reference field without changing the referenced object."""
    return dict(bytes=ref["bytes"] + 1, revision=ref["revision"] + 1,
                kind="audit" if ref["kind"] != "audit" else "origin",
                sha256=reference(ref["kind"], b"unrelated J2 input")["sha256"])


def link_cases(full, approved):
    # Record order is topological. Repair all downstream links to isolate
    # the selected edge, including when the damaged record is itself hashed.
    for index, record in enumerate(full[1:], 1):
        for source in full[:index]:
            role = source["kind"]
            for field, value in mutations(record[role]).items():
                records = deepcopy(full)
                records[index][role] = dict(record[role], **{field: value})
                relink(records, index)
                name = f"link-{record['kind']}-{role}-{field}"
                yield name, records, approved, (), "INVALID"


def cases():
    original = vectors()
    evidence.check_chain(*original)
    approved = {evidence.key(node): node["statement"] for node in original[1]["nodes"]}
    yield "v1", original, approved, (), None
    full = deepcopy(original)
    for i in range(len(full[1]["nodes"])):
        set_outcomes(full, i, ["CHECKED"])
    relink(full)

    for mask in range(64):
        records = deepcopy(full)
        for i in range(6):
            if not mask & (1 << i):
                set_outcomes(records, i, [])
        relink(records)
        yield f"roots-{mask}", records, approved, (), None

    # B has no dependents. Vary it without accidentally invalidating an
    # already checked caller. Include a checked proof with an open sibling.
    for mask in range(16):
        for codes in ([], ["CHECKED"], ["COUNTEREXAMPLE"], ["INVALID_EVIDENCE"],
                      ["TIMEOUT"], ["UNRESOLVED_PREMISE"], ["UNSUPPORTED_FEATURE"],
                      ["CHECKED", "COUNTEREXAMPLE"], ["CHECKED", "TIMEOUT"]):
            records = deepcopy(full)
            records[3]["issues"] = [v for i, v in enumerate(ISSUES) if mask & (1 << i)]
            set_outcomes(records, 0, codes)
            relink(records)
            yield f"mix-{mask}-{'-'.join(codes)}", records, approved, (), None

    both = deepcopy(full)
    both[0]["targets"].append(dict(target="gpu", configuration=reference("configuration", b"gpu")))
    for record, field in zip(both[1:], ("nodes", "submissions", "findings"), strict=True):
        record[field] += [dict(row, target="gpu") for row in deepcopy(record[field])]
    two = {evidence.key(node): node["statement"] for node in both[1]["nodes"]}
    relink(both)
    yield "both", both, two, (), None
    split = deepcopy(both)
    set_outcomes(split, 0, [])  # cpu lacks B
    set_outcomes(split, 8, [])  # gpu lacks E
    relink(split)
    yield "complementary", split, two, (), None

    for name in ("missing-root", "cycle", "wrong-assumptions", "stale-bundle", "wrong-finding",
                 "graph-request", "bundle-request", "bundle-graph"):
        records = deepcopy(full)
        _, graph, bundle, decision = records
        if name == "missing-root":
            for rows in (graph["nodes"], bundle["submissions"], decision["findings"]):
                rows.pop(0)
        elif name == "cycle":
            graph["nodes"][1]["requires"] = ["T"]
        elif name == "wrong-assumptions":
            graph["nodes"][0]["assumptions"].pop()
        elif name == "wrong-finding":
            decision["findings"][0]["target"] = "gpu"
        relink(records)
        if name == "stale-bundle":
            decision["bundle"] = original[3]["bundle"]
        elif name in ("graph-request", "bundle-request", "bundle-graph"):
            # Recompute all downstream links, leaving just one stale edge.
            if name == "graph-request":
                graph["request"] = reference("request", b"unrelated request")
            elif name == "bundle-request":
                bundle["request"] = reference("request", b"unrelated request")
            else:
                bundle["graph"] = reference("graph", b"unrelated graph")
            relink(records, 1 if name == "graph-request" else 2)
        yield name, records, approved, (), "INVALID"

    yield from link_cases(full, approved)

    # Simulate a revoked checker and a revoked premise independently of
    # the issued decision. The Lean model receives no synthetic issue flag.
    yield "revoked-checker", full, approved, (CHECKER["sha256"],), "INVALID"
    revoked = deepcopy(full)
    payload = reference("proof", b"withdrawn domain proof")
    revoked[2]["submissions"][1]["candidates"][0]["payload"] = payload
    relink(revoked)
    yield "revoked-premise", revoked, approved, (payload["sha256"],), "INVALID"

    model = deepcopy(full)
    model[0]["profile"] = "M0"
    del model[0]["source"], model[0]["mapping"]
    for rows in (model[1]["nodes"], model[2]["submissions"], model[3]["findings"]):
        rows.pop(0)
    relink(model)
    yield "model", model, approved, (), "ACCEPTED"


def corpus():
    for name, records, approved, revoked, rejection in cases():
        request, graph, bundle, decision = records
        projected = project(records, approved, revoked)
        try:
            if revoked:
                policy = dict(checker=CHECKER["sha256"], plan=projected["expected"]["graph"]["sha256"],
                              revoked=revoked, valid_from=0, expires=trust.MAX_EPOCH)
                for row in bundle["submissions"]:
                    for candidate in row["candidates"]:
                        trust.eligible(policy, candidate["payload"]["sha256"])
            actual = evidence.derive_decision(request, graph, bundle, audit=decision["audit"],
                                              findings=decision["findings"], issues=decision["issues"])
            # Compare the supplied links even for a fully relinked mutation.
            evidence.check_chain(request, graph, bundle, dict(decision, disposition=actual["disposition"]))
        except trust.Denied as exc:
            require(revoked and str(exc) == "REVOKED", "unexpected trust failure")
            expected = dict(disposition="INVALID")
        except ValueError as exc:
            if name.startswith("link-"):
                reason = "expected one matching shape" if name.endswith(("-kind", "-revision")) else "stale link"
                require(str(exc) == reason, f"wrong link rejection: {name} ({exc})")
            else:
                require(str(exc) in {"open premise", "incorrect roots", "incorrect dependencies",
                                     "incorrect assumptions", "incorrect coverage", "stale link"}
                        and (rejection == "INVALID" or name.startswith("roots-")), f"unexpected rejection: {name}")
            expected = dict(disposition="INVALID")
        else:
            expected = dict(disposition=actual["disposition"], issues=actual["issues"],
                            reasons=[row["reasons"] for row in actual["findings"]])
        require(rejection is None or expected["disposition"] == rejection, f"unexpected result: {name}")
        yield name, projected, expected


def binding_controls(baseline):
    """Model-only substitutions after projection. Keep the other side fixed."""
    for role in ("statement", "approval", "checker", "origin", "payload"):
        for field in ("kind", "revision", "bytes", "sha256"):
            batch = deepcopy(baseline)
            if role == "statement":
                ref = batch["rows"][0]["goal"]["statement"]
            elif role == "approval":
                ref = batch["approved"][0]
            else:
                ref = batch["rows"][0]["results"][0]["used"][role]
            ref[field] = mutations(ref)[field]
            yield f"binding-{role}-{field}", batch, dict(disposition="INVALID")


def compare(samples, output):
    lines = output.splitlines()
    require(len(lines) == len(samples) and output.endswith(b"\n"), "incomplete J1 output")
    for index, ((name, batch, expected), line) in enumerate(zip(samples, lines, strict=True)):
        actual = json.loads(line, object_pairs_hook=unique_object)
        require(type(actual) is dict and set(actual) == {"caseId", "disposition", "wireDisposition", "issues", "reasons"}
                and type(actual["caseId"]) is int and actual["caseId"] == index, f"wrong J1 output: {name}")
        require(type(actual["issues"]) is list and type(actual["reasons"]) is list
                and len(actual["reasons"]) == len(batch["rows"])
                and all(type(row) is list and row for row in actual["reasons"]), f"incomplete J1 rows: {name}")
        actual["reasons"] = [sorted(row) for row in actual["reasons"]]
        require(actual["wireDisposition"] == expected.get("wireDisposition", expected["disposition"])
                and all(actual[k] == v for k, v in expected.items()), f"admission disagreement: {name}")


def intern(batch):
    """Intern equality-only fields with one injective table per batch."""
    table = {}

    def encode(value, field=None):
        if field == "sha256":
            return list(value.encode("ascii"))
        if field == "revoked":
            return [encode(digest, "sha256") for digest in value]
        if field in ("kind", "code", "issues", "revision", "bytes"):
            return value
        if isinstance(value, str):
            return table.setdefault(value, len(table))
        if isinstance(value, list):
            return [encode(item) for item in value]
        return {key: encode(item, key) for key, item in value.items()}

    encoded = encode(dict(batch, bridge="B"))
    return encoded, list(table)


def symbols(batch):
    return intern(batch)[0]


def record_fixtures():
    """Freeze typed inputs, then challenge the complete bytes independently."""
    for name, records, approved, _, _ in cases():
        if name not in {"model", "both", "roots-63", "v1"}:
            continue
        yield name, records, approved
        if name == "both":
            # Give J1 a self-consistent but possibly stale typed witness.
            # For "unbound", even J11's consumer plan agrees with the rows,
            # but its arithmetic formula does not describe the contract object.
            for entry in evidence.REGISTRY["functions"]:
                raw = canonical(object_checks.formula(entry))
                request = dict(records[0], entry=entry, contract=reference("contract", raw))
                stale = dict(request, contract=reference("contract", canonical(object_checks.stale_formula(entry))))
                variants = [(label, request, values) for label, values in object_checks.projection_variants(request)]
                variants.append(("unbound", stale, object_checks.projections(stale)))
                for label, intent, values in variants:
                    changed = (intent, *deepcopy(records[1:]))
                    plan = {k: reference("statement", canonical(v)) for k, v in values.items()}
                    for node in changed[1]["nodes"]:
                        node["statement"] = plan[evidence.key(node)]
                    relink(changed)
                    yield f"projection-{entry}-{label}", changed, plan
        if name == "roots-63":
            many = deepcopy(records)
            set_outcomes(many, 0, ["CHECKED"] * 8)
            many[2]["submissions"][0]["candidates"].sort(key=lambda v: v["payload"]["sha256"])
            relink(many)
            yield "eight", many, approved

            wide = deepcopy(records)
            for i in range(1, 16):
                target = f"t{i:02d}" + "_" * 61
                ref = reference("configuration", target.encode("ascii"))
                wide[0]["targets"].append(dict(target=target, configuration=ref))
                for record, field in zip(wide[1:], ("nodes", "submissions", "findings"), strict=True):
                    record[field].extend(dict(row, target=target) for row in record[field][:6])
            relink(wide)
            plan = {evidence.key(row): row["statement"] for row in wide[1]["nodes"]}
            yield "wide", wide, plan
        if name in ("model", "roots-63"):
            credit = deepcopy(records)
            credit[0]["entry"] = "credit"
            relink(credit)
            yield f"{name}-credit", credit, approved


def record_fixture(name, records, approved, *, reported=None):
    request, graph, bundle, prior = records
    decision = evidence.derive_decision(request, graph, bundle, audit=prior["audit"],
                                        findings=prior["findings"], issues=prior["issues"])
    evidence.check_chain(request, graph, bundle, decision)
    if reported is not None:
        # Keep the original rows and profile in the typed plan, but bind
        # every record to the other profile's actual request bytes.
        graph, bundle = deepcopy((graph, bundle))
        relink((reported, graph, bundle, decision))
    projected = project((request, graph, bundle, decision), approved)
    if reported is not None:
        projected["expected"]["request"] = evidence.record_ref("request", reported)
    batch, names = intern(projected)
    context = dict(names=names, coverage=reference_checks.literal(graph["coverage"]),
                   audit=reference_checks.literal(decision["audit"]))
    raw = {r["kind"]: canonical(r) for r in (graph, bundle, decision)}
    packet = {key: list(value) for key, value in raw.items()}
    base = dict(batch=batch, context=context, wire=reference_checks.wire(projected), packet=packet)
    yield name, base, decision["disposition"] == "ACCEPTED"
    if name != "roots-63":
        return

    revoked = dict(batch, revoked=[batch["approved"][0]["sha256"]])
    yield "revoked", dict(base, batch=revoked), False
    # Change every copy of one identity and repair all downstream links.
    # J5 sees graph and bundle sizes, J6 adds request size, J7 checks digests.
    for index, role in enumerate(("request", "graph", "bundle"), start=1):
        ref = decision[role]
        for field, label in (("bytes", "declared"), ("sha256", "digest")):
            stale = ref | {field: mutations(ref)[field]}
            altered = deepcopy((request, graph, bundle, decision))
            for child in altered[index:]:
                child[role] = stale
            relink(altered, index)
            witness = project(altered, approved)
            witness["expected"][role] = stale
            changed, table = intern(witness)
            require(table == names, "unexpected symbol change")
            payload = {r["kind"]: list(canonical(r)) for r in altered[1:]}
            changed_case = dict(batch=changed, context=context, wire=reference_checks.wire(witness), packet=payload)
            yield f"{label}-{role}", changed_case, field == "sha256" or role == "request"

    for label, key, changed in record_mutations(raw, graph, bundle, decision):
        require(changed != raw[key], f"ineffective record mutation: {label}")
        # A changed audit, for example, can still be a valid decision in
        # isolation. It must match this consumer's original context too.
        try:
            decoded = evidence.decode(changed)
            evidence.check_chain(request, *(decoded if r["kind"] == key else r for r in (graph, bundle, decision)))
        except ValueError:
            pass
        else:
            require(key == "decision" and decoded["audit"] != decision["audit"],
                    f"unexpected valid chain: {label}")
        yield label, dict(base, packet=packet | {key: list(changed)}), False

    for field, value in (("aliases", names + names[:1]), ("missing", []),
                         ("excess", names + [f"extra{i}" for i in range(28 - len(names))]),
                         ("punctuation", names + ['x","request":"y'])):
        yield field, dict(base, context=dict(context, names=value)), False
    for key, value in base["wire"].items():
        yield f"detached-{key}", dict(base, wire=base["wire"] | {key: value[:-1]}), False


def record_mutations(raw, graph, bundle, decision):
    for key, data in raw.items():
        yield f"{key}-truncated", key, data[:-1]
        yield f"{key}-suffix", key, data + b"\n"
        yield f"{key}-duplicate", key, b'{"revision":1,' + data[1:]
        yield f"{key}-nonascii", key, data[:-1] + b"\xff"
        yield f"{key}-revision", key, canonical(dict(evidence.decode(data), revision=2))
    for record in (graph, bundle, decision):
        key = record["kind"]
        for role in ("request", "graph", "bundle"):
            if role in record:
                ref = record[role]
                stale = dict(ref, sha256=mutations(ref)["sha256"])
                yield f"{key}-{role}", key, canonical(record | {role: stale})
    for record, field in ((graph, "nodes"), (bundle, "submissions"), (decision, "findings")):
        rows = record[field]
        swapped = [rows[1], rows[0], *rows[2:]]
        yield field, record["kind"], canonical(record | {field: swapped})
    for record, field in ((graph, "coverage"), (decision, "audit")):
        changed = dict(record[field], sha256=mutations(record[field])["sha256"])
        yield field, record["kind"], canonical(record | {field: changed})
    yield "target", "graph", raw["graph"].replace(b'"cpu"', b'"gpu"', 1)
    for record, field, ref in (
        (graph, "statement", graph["nodes"][0]["statement"]),
        (bundle, "payload", bundle["submissions"][0]["candidates"][0]["payload"]),
    ):
        key = record["kind"]
        stale = dict(ref, sha256=mutations(ref)["sha256"])
        yield field, key, raw[key].replace(reference_checks.fragment(ref), reference_checks.fragment(stale), 1)
    yield "outcome", "decision", raw["decision"].replace(b'"CHECKED"', b'"TIMEOUT"', 1)
    yield "disposition", "decision", canonical(dict(decision, disposition="INVALID"))
    yield "issues", "decision", canonical(dict(decision, issues=["STALE_TRUST"]))


def request_intent(request):
    """Only the consumer's variable fields. Lean supplies the fixed v1 literals."""
    result = dict(entry=request["entry"], profile=request["profile"])
    for field in ("contract", "model", "policy", "semantics", "trust", "source", "mapping"):
        result[field] = reference_checks.literal(request[field]) if field in request else None
    result["targets"] = [dict(target=t["target"], configuration=reference_checks.literal(t["configuration"]))
                         for t in request["targets"]]
    return result


def request_variants(name, request):
    """Challenge the raw record, then the typed intent with matching raw bytes."""
    raw = canonical(request)
    if name == "roots-63":
        for label, data in (
            ("short", raw[:-1]), ("suffix", raw + b"\n"), ("nonascii", raw[:-1] + b"\xff"),
            ("duplicate", b'{"revision":1,' + raw[1:]),
            ("space", raw.replace(b":", b": ", 1)), ("bom", b"\xef\xbb\xbf" + raw),
            ("escaped", raw.replace(b'"cpu"', br'"\u0063pu"')),
            ("unsorted", raw.replace(
                b'"action":"evaluate",', b'').replace(b',"entry"', b',"action":"evaluate","entry"')),
        ):
            yield label, request, data
        for key, value in (("revision", 2), ("action", "simulate"), ("kind", "receipt"),
                           ("mode", "unrestricted"), ("unknown", 1), ("entry", "credit")):
            yield key, request, canonical(request | {key: value})
        for key in ("contract", "model", "policy", "semantics", "trust", "mapping", "source"):
            ref = request[key]
            changed = dict(ref, sha256=mutations(ref)["sha256"])
            yield f"stale-{key}", request, canonical(request | {key: changed})
            wrong = request | {key: dict(ref, kind="audit")}
            yield f"role-{key}", wrong, canonical(wrong)
        for key in ("source", "mapping"):
            partial = {k: v for k, v in request.items() if k != key}
            yield f"missing-{key}", partial, canonical(partial)
        for key, value in (("entry", "unlistedx"), ("profile", "M0"), ("profile", "X0")):
            wrong = request | {key: value}
            yield f"bad-{key}-{value}", wrong, canonical(wrong)
        for field, value in (("revision", 2), ("bytes", 0), ("sha256", "A" * 64)):
            wrong = dict(request, contract=request["contract"] | {field: value})
            yield f"bad-contract-{field}", wrong, canonical(wrong)
        target = request["targets"][0]
        for i, word in enumerate(("", "Cpu", "0pu", "c u", "cpU", "c/u", "c" * 65)):
            altered = dict(request, targets=[dict(target, target=word)])
            yield f"target-{i}", altered, canonical(altered)
        renamed = dict(request, targets=[dict(target, target="gpu")])
        yield "retargeted", renamed, canonical(renamed)
        for count in (0, 17):
            changed = dict(request, targets=[dict(target, target=f"cpu{i:02d}") for i in range(count)])
            yield f"targets-{count}", changed, canonical(changed)
        wrong = dict(request, targets=[dict(target, configuration=request["contract"])])
        yield "configuration-role", wrong, canonical(wrong)
    if name == "model":
        for k in ("source", "mapping"):
            altered = request | {k: reference(k, b"unexpected")}
            yield f"forbidden-{k}", altered, canonical(altered)
    if name == "both":
        a, b = request["targets"]
        for label, targets in (("reversed", [b, a]), ("repeated", [a, a]),
                               ("duplicate-name", [a, dict(b, target=a["target"])])):
            altered = dict(request, targets=targets)
            yield label, altered, canonical(altered)
        swapped = [dict(a, configuration=b["configuration"]), dict(b, configuration=a["configuration"])]
        yield "configuration-swap", request, canonical(dict(request, targets=swapped))
        for label, left, right in (("prefix", "cpu", "cpu0"), ("dash", "a-", "a0"),
                                   ("digit", "a9", "a_"), ("underscore", "a_", "aa")):
            pair = [dict(a, target=left), dict(b, target=right)]
            for suffix, targets in (("ascending", pair), ("descending", pair[::-1])):
                changed = dict(request, targets=targets)
                yield f"{label}-{suffix}", changed, canonical(changed)


def request_result(case, ok, intent, raw):
    """Use the schema, registry and independent expected length as the Python oracle."""
    try:
        decoded = evidence.decode(canonical(intent))
        targets = [t["target"] for t in decoded["targets"]]
        evidence.ordered(targets)
    except ValueError:
        return dict(valid=False, matched=False, accepted=False)
    batch, names = case["batch"], case["context"]["names"]
    try:
        keys = [(names[t], names[k]) for t in batch["targets"] for k in batch["claims"]]
        plan = keys == [evidence.key(row) for row in evidence.obligations(decoded)] and names[batch["bridge"]] == "B"
    except IndexError:
        plan = False
    matched = plan and len(raw) == batch["expected"]["request"]["bytes"] and raw == canonical(decoded)
    return dict(valid=True, matched=matched, accepted=matched and ok)


def record_suite(configuration=None):
    checks, trials = [], []

    def add(label, index, intent, raw):
        _, case, ok = checks[index]
        data = dict(recordId=index, intent=request_intent(intent), raw=list(raw))
        result = request_result(case, ok, intent, raw)
        result["identity"] = identity_checks.decision(case, raw, result["accepted"])
        trials.append((label, data, result))

    for name, records, approved in record_fixtures():
        request = records[0]
        first = len(checks)
        for check in record_fixture(name, records, approved):
            checks.append(check)
            add(check[0], len(checks) - 1, request, canonical(request))
        for label, intent, raw in request_variants(name, request):
            add(f"{name}-{label}", first, intent, raw)
        if name == "model":
            if configuration is not None:
                indexed = deepcopy(records)
                indexed[0]["targets"][0]["configuration"] = reference("configuration", configuration)
                relink(indexed)
                checks.extend(record_fixture("indexed", indexed, approved))
                add("indexed", len(checks) - 1, indexed[0], canonical(indexed[0]))
            source = vectors()[0]
            checks.extend(record_fixture("missing-bridge", records, approved, reported=source))
            add("missing-bridge", len(checks) - 1, source, canonical(source))
    require(len({label for label, _, _ in trials}) == len(trials), "duplicate request label")
    return checks, trials


def store_input(values, indices, key, value):
    if key not in indices:
        indices[key] = len(values)
        values.append(value)
    return indices[key]


def sample_transport(inputs):
    batches, wires, samples = [], [], []
    batch_ids, wire_ids = {}, {}
    for item in inputs:
        batch, wire = item["batch"], item["wire"]
        samples.append(dict(caseId=item["caseId"],
                            batchId=store_input(batches, batch_ids, canonical(batch), batch),
                            wireId=store_input(wires, wire_ids, canonical(wire), wire)))
    return dict(batches=batches, wires=wires, samples=samples)


def transport(checks, trials):
    """Share exact typed inputs only. Do not pool results or match by digest."""
    batches, blobs, rows, requests = [], [], [], []
    batch_ids, blob_ids = {}, {}

    def store_bytes(raw):
        return store_input(blobs, blob_ids, bytes(raw), raw)

    for i, (_, case, _) in enumerate(checks):
        batch_id = store_input(batches, batch_ids, canonical(case["batch"]), case["batch"])
        ids = {f"{k}Id": store_bytes(raw) for k, raw in case["packet"].items()}
        rows.append(dict(caseId=i, batchId=batch_id, context=case["context"], wire=case["wire"], **ids))
    for i, (_, trial, _) in enumerate(trials):
        requests.append(dict(caseId=i, recordId=trial["recordId"], intent=trial["intent"],
                             rawId=store_bytes(trial["raw"])))
    hashes = list(identity_checks.hashes(blobs, rows, requests, store_bytes))
    return dict(batches=batches, blobs=blobs, checks=rows, requests=requests, hashes=hashes)


def record_transport(suite):
    """Use one JSON code point per byte, including NUL and malformed UTF-8."""
    return canonical(dict(suite, blobs=[bytes(raw).decode("latin-1") for raw in suite["blobs"]]))


def compare_requests(trials, lines):
    require(len(lines) == len(trials), "incomplete J6 output")
    for index, ((name, data, expected), line) in enumerate(zip(trials, lines, strict=True)):
        actual = json.loads(line, object_pairs_hook=unique_object)
        require(canonical(actual) == canonical(dict(caseId=index, recordId=data["recordId"], **expected)),
                f"request disagreement: {name}")


def compare_records(checks, lines):
    require(len(lines) == len(checks), "incomplete J5 output")
    for index, ((name, _, expected), line) in enumerate(zip(checks, lines, strict=True)):
        actual = json.loads(line, object_pairs_hook=unique_object)
        require(canonical(actual) == canonical(dict(caseId=index, accepted=expected)),
                f"record disagreement: {name}")


def reference_probes():
    records = vectors()
    # The published bundle is empty. Reuse the existing proof and witness fixture.
    set_outcomes(records, 0, ["CHECKED", "COUNTEREXAMPLE"])
    relink(records)
    return reference_checks.probes(records)


def run(compiler, root, work, run_tool):
    """Use only staged Lean sources and generated cases, with a fresh module path."""
    work.mkdir()
    env = dict(LEAN_PATH=str(work), PATH="/usr/bin:/bin", HOME=str(work), TMPDIR=str(work), LANG="C.UTF-8")
    flags = [compiler, "-DwarningAsError=true"]
    modules = ("Admission", "Reference", "RecordBinding", "RequestBinding", "RecordIdentity", "ObjectResolution",
               "ObjectClosure", "ObjectReader", "ObjectDecoder", "ImageImports", "StatementBinding", "StatementConstruction")
    for name in (*modules, "AdmissionTests", "ObjectDecoderTests", "ImageImportsTests", "StatementConstructionTests"):
        filename = f"{name}.lean"
        (work / filename).write_bytes((root / "lean" / filename).read_bytes())
    for name in modules:
        run_tool([*flags, "-o", f"{name}.olean", f"{name}.lean"], env=env, cwd=work)
    planner_bytes = construction_checks.exercise(flags, env, work, run_tool, request_intent)
    package, decoder_bytes = decoder_checks.exercise(flags, env, work, run_tool)
    from tools import image_imports
    decoder_bytes += image_imports.exercise(flags, env, work, run_tool)
    from tools import trust_refinement
    trust_refinement.exercise(compiler, root, work / "refinement")
    samples = list(corpus())
    _, accepted, verdict = next(row for row in samples if row[0] == "roots-63")
    require(verdict["disposition"] == "ACCEPTED", "missing positive reference control")
    controls = list(binding_controls(accepted))
    cases = samples + controls
    inputs = [dict(caseId=i, batch=symbols(case), wire=reference_checks.wire(case))
              for i, (_, case, _) in enumerate(cases)]
    for name, wire in reference_checks.controls(accepted):
        inputs.append(dict(caseId=len(inputs), batch=symbols(accepted), wire=wire))
        cases.append((name, accepted, dict(verdict, wireDisposition="INVALID")))
    probes = list(reference_probes())
    data = canonical(sample_transport(inputs))
    raw = canonical([dict(caseId=i, **probe) for i, (_, probe, _) in enumerate(probes)])
    checks, trials = record_suite(package.index)
    suite = transport(checks, trials)
    identities = list(identity_checks.probes(suite))
    objects = list(object_checks.probes(checks, trials, package.index))
    store = object_checks.extend(suite, objects)
    closures = list(closure_checks.probes(objects, trials, checks, store))
    concrete = list(decoder_checks.certificates(package, objects, trials, checks, store))
    closures.extend(concrete)
    suite["closures"] = [dict(caseId=i, model=None) | data for i, (_, data, _) in enumerate(closures)]
    reads = list(reader_checks.probes(suite, closures, store, work))
    suite["reads"] = [dict(caseId=i, **data) for i, (_, data, _) in enumerate(reads)]
    selections = list(statement_checks.probes(suite, reads, store_input))
    suite["selections"] = [dict(caseId=i, **data) for i, (_, data, _) in enumerate(selections)]
    constructions = list(construction_checks.probes(suite, selections))
    suite["constructions"] = [dict(caseId=i, **data) for i, (_, data, _) in enumerate(constructions)]
    records = record_transport(suite)
    require(planner_bytes + decoder_bytes + len(data) + len(raw) + len(records) <= 8 * evidence.MAX_RECORD,
            "oversized admission corpus")
    (work / "cases.json").write_bytes(data)
    (work / "references.json").write_bytes(raw)
    (work / "records.json").write_bytes(records)
    try:
        output = run_tool([*flags, "--run", "AdmissionTests.lean"], env=env, cwd=work, limit=evidence.MAX_RECORD)
    except subprocess.CalledProcessError as exc:
        print((exc.output or b"")[:4096].decode("utf-8", "replace"), flush=True)
        raise
    lines = output.splitlines(keepends=True)
    require(output.endswith(b"\n"), "unterminated admission output")
    compare(cases, b"".join(lines[:len(cases)]))
    boundary = len(cases) + len(probes)
    reference_checks.compare(probes, lines[len(cases):boundary])
    compare_records(checks, lines[boundary:boundary + len(checks)])
    boundary += len(checks)
    compare_requests(trials, lines[boundary:boundary + len(trials)])
    boundary += len(trials)
    reference_checks.compare(identities, lines[boundary:boundary + len(identities)], stage="J7")
    boundary += len(identities)
    reference_checks.compare(objects, lines[boundary:boundary + len(objects)], stage="J8")
    boundary += len(objects)
    reference_checks.compare(closures, lines[boundary:boundary + len(closures)], stage="J9")
    boundary += len(closures)
    reference_checks.compare_fields(reads, lines[boundary:boundary + len(reads)], stage="J10")
    boundary += len(reads)
    reference_checks.compare_fields(selections, lines[boundary:boundary + len(selections)], stage="J11")
    reference_checks.compare_fields(constructions, lines[boundary + len(selections):], stage="J12")
    print(f"J1 admission model matched {len(samples)} Python cases.", flush=True)
    print(f"J2 rejected {len(controls)} typed reference substitutions.", flush=True)
    print(f"J3 matched {len(probes)} reference slices and rejected "
          f"{len(cases) - len(samples) - len(controls)} wire substitutions.", flush=True)
    print(f"J5 matched {len(checks)} whole-record checks.", flush=True)
    print(f"J6 matched {len(trials)} request checks.", flush=True)
    print(f"J7 matched {len(identities)} framed identities and {len(trials)} decision results.", flush=True)
    print(f"J8 matched {len(objects)} direct object inventories.", flush=True)
    print(f"J9 matched {len(closures)} dependency closures.", flush=True)
    print(f"J10 matched {len(reads)} bounded object reads.", flush=True)
    print(f"J11 matched {len(selections)} consumer statement selections.", flush=True)
    print(f"J12 matched {len(constructions)} reconstructed statement checks.", flush=True)
    print(f"J13 matched {len(concrete)} concrete dependency closures and snapshots.", flush=True)
