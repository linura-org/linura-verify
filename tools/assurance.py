"""J1 differential tests only. The Lean result cannot authorize a request."""

from copy import deepcopy
from graphlib import TopologicalSorter
import json
from pathlib import Path
import subprocess

from tools import evidence, trust
from tools.evidence import canonical, reference
from tools.repository import require, unique_object

ROOT = Path(__file__).resolve().parents[1]
CHECKER = reference("checker", b"simulated J1 checker")
ORIGIN = reference("origin", b"J1 regression")
ISSUES = ("POLICY_VIOLATION", "REVOKED_CHECKER", "STALE_TRUST", "UNSUPPORTED_SCOPE")


def vectors():
    base = ROOT / "contracts/vectors/v1"
    return tuple(evidence.decode((base / f"{k}.json").read_bytes()) for k in ("request", "graph", "bundle", "decision"))


def key(row):
    return dict(target=row["target"], claim=row["claim"])


def goal(row):
    return dict(key=key(row), statement=row["statement"]["sha256"],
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
        candidates = [dict(kind=c["payload"]["kind"], payload=c["payload"]["sha256"],
                           checker=c["checker"]["sha256"]) for c in submitted["candidates"]]
        results = [dict(used=c, code=code) for c, code in zip(candidates, found["outcomes"], strict=True)]
        rows.append(dict(goal=goal(node), submission=key(submitted), finding=key(found),
                         candidates=candidates, results=results))
    # Keep the independently recomputed identities separate from reported links.
    links = {item["kind"]: reference(item["kind"], canonical(item))["sha256"] for item in records[:3]}
    observed = {kind: decision[kind]["sha256"] for kind in links}
    links.update(graphRequest=links["request"], bundleRequest=links["request"], bundleGraph=links["graph"])
    observed.update(graphRequest=graph["request"]["sha256"], bundleRequest=bundle["request"]["sha256"],
                    bundleGraph=bundle["graph"]["sha256"])
    return dict(targets=targets, claims=list(deps), required=required, order=list(TopologicalSorter(deps).static_order()),
                expected=links, observed=observed,
                approved=[CHECKER["sha256"]], revoked=list(revoked), rows=rows, issues=decision["issues"])


def set_outcomes(records, index, codes):
    _, _, bundle, decision = records
    row = decision["findings"][index]
    row.update(outcomes=codes, reasons=evidence.reasons(row["claim"], codes))
    candidates = []
    for i, code in enumerate(codes):
        kind = "witness" if code == "COUNTEREXAMPLE" else "proof"
        candidates.append(dict(checker=CHECKER, origin=ORIGIN, payload=reference(kind, f"fixture/{i}".encode())))
    bundle["submissions"][index]["candidates"] = candidates


def relink(records):
    request, graph, bundle, decision = records
    graph["request"] = bundle["request"] = decision["request"] = reference("request", canonical(request))
    bundle["graph"] = decision["graph"] = reference("graph", canonical(graph))
    decision["bundle"] = reference("bundle", canonical(bundle))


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
                bundle["graph"] = decision["graph"] = reference("graph", canonical(graph))
            elif name == "bundle-request":
                bundle["request"] = reference("request", b"unrelated request")
            else:
                bundle["graph"] = reference("graph", b"unrelated graph")
            decision["bundle"] = reference("bundle", canonical(bundle))
        yield name, records, approved, (), "INVALID"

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
                policy = dict(checker=CHECKER["sha256"], plan=projected["expected"]["graph"],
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
            require(str(exc) in {"open premise", "incorrect roots", "incorrect dependencies",
                                 "incorrect assumptions", "incorrect coverage", "stale link"}
                    and (rejection == "INVALID" or name.startswith("roots-")), f"unexpected rejection: {name}")
            expected = dict(disposition="INVALID")
        else:
            expected = dict(disposition=actual["disposition"], issues=actual["issues"],
                            reasons=[row["reasons"] for row in actual["findings"]])
        require(rejection is None or expected["disposition"] == rejection, f"unexpected result: {name}")
        yield name, projected, expected


def compare(samples, output):
    lines = output.splitlines()
    require(len(lines) == len(samples) and output.endswith(b"\n"), "incomplete J1 output")
    for (name, _, expected), line in zip(samples, lines, strict=True):
        actual = json.loads(line, object_pairs_hook=unique_object)
        require(set(actual) == {"disposition", "issues", "reasons"}, "wrong J1 output")
        actual["reasons"] = [sorted(row) for row in actual["reasons"]]
        require(all(actual[k] == v for k, v in expected.items()), f"admission disagreement: {name}")


def symbols(batch):
    """Intern equality-only fields with one injective table per batch."""
    table = {}

    def encode(value, field=None):
        if field in ("kind", "code", "issues"):
            return value
        if isinstance(value, str):
            return table.setdefault(value, len(table))
        if isinstance(value, list):
            return [encode(item) for item in value]
        return {key: encode(item, key) for key, item in value.items()}

    return encode(dict(batch, bridge="B"))


def run(compiler, root, work, run_tool):
    """Use only staged Lean sources and generated cases, with a fresh module path."""
    work.mkdir()
    env = dict(LEAN_PATH=str(work), PATH="/usr/bin:/bin", HOME=str(work), TMPDIR=str(work), LANG="C.UTF-8")
    flags = [compiler, "-DwarningAsError=true"]
    for name in ("Admission", "AdmissionTests"):
        filename = f"{name}.lean"
        (work / filename).write_bytes((root / "lean" / filename).read_bytes())
    run_tool([*flags, "-o", "Admission.olean", "Admission.lean"], env=env, cwd=work)
    samples = list(corpus())
    data = canonical([symbols(case) for _, case, _ in samples])
    require(len(data) <= 8 * evidence.MAX_RECORD, "oversized J1 corpus")
    (work / "cases.json").write_bytes(data)
    try:
        output = run_tool([*flags, "--run", "AdmissionTests.lean"], env=env, cwd=work, limit=evidence.MAX_RECORD)
    except subprocess.CalledProcessError as exc:
        print((exc.output or b"")[:4096].decode("utf-8", "replace"), flush=True)
        raise
    compare(samples, output)
    print(f"J1 admission model matched {len(samples)} Python cases.", flush=True)
