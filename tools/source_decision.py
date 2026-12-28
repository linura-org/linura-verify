"""Experimental R0 metadata for the local arithmetic consumer. No report import."""

from hashlib import sha256
import json

from tools import evidence, replay, repository
from tools.evidence import canonical, reference
from tools.repository import require

# Projections of the checked conjunctions. B runs from source to model.
FIELDS = {"D": "domain", "T": "total", "S": "safe", "F": "functional", "E": "effectFree"}


def cases(path, entries):
    with path.open("rb") as stream:
        data = stream.read(4097)
    require(0 < len(data) <= 4096, "case file size")
    repository.scan_json(data, max_depth=3, max_string=32, ascii_only=False)
    value = repository.read_json(path, integer_only=True)
    require(type(value) is dict and set(value) == {"revision", *entries}
            and type(value["revision"]) is int and value["revision"] == 1, "unexpected case revision or keys")
    for entry in entries:
        rows = value[entry]
        require(type(rows) is list and 1 <= len(rows) <= 16, "expected 1 to 16 cases per entry")
        previous = ()
        for row in rows:
            require(type(row) is list and len(row) == 3
                    and all(type(n) is int and 0 <= n <= 255 for n in row), "expected three bytes")
            pair = tuple(row[:2])
            require(previous < pair, "duplicate or unordered case inputs")
            previous = pair
    return {entry: value[entry] for entry in entries}


def ref(kind, obj):
    return reference(kind, canonical(obj))


def plan(root, build, subject, checker, target, entries):
    """Construct the graph independently of any submitted packet or worker output."""
    registry = repository.read_json(root / "contracts/claims.json")
    repository.check_profiles(registry)
    require(registry["revision"] == 2 and registry == evidence.REGISTRY
            and repository.read_json(root / "contracts/evidence-v1.schema.json") == evidence.SCHEMA,
            "unrecognized registry or metadata schema")
    contract = repository.read_json(root / "contracts/arithmetic-v1.json", integer_only=True)
    clauses = cases(root / "contracts/source-cases.json", entries)
    plans = {}
    for entry in entries:
        mapping = build["mappings"][entry]
        model = contract["models"][entry]
        source = (root / f"crates/arithmetic-fixtures/src/{entry}.rs").read_bytes()
        require(mapping["entry"] == entry and sha256(source).hexdigest() == mapping["source"],
                "incorrect source mapping")
        config = dict(rust=build["rust"], flags=build["flags"])
        formula = dict(profile=contract["profile"], spec=f"Fixtures.{entry}",
                       witnesses=model["witnesses"], cases=clauses[entry])
        request = dict(kind="request", revision=1, profile="R0", entry=entry,
                       action="evaluate", mode="experimental", source=reference("source", source),
                       mapping=ref("mapping", mapping), model=ref("model", model),
                       contract=ref("contract", formula), semantics=ref("semantics", dict(subject=subject)),
                       policy=ref("policy", registry),
                       trust=ref("trust", dict(checker=checker, axioms=["propext"])),
                       targets=[dict(target=target, configuration=ref("configuration", config))])
        req = ref("request", request)
        nodes = []
        statements = {}
        for row in evidence.obligations(request):
            label = row["claim"]
            field = "mapping" if label == "B" else "model." + FIELDS[label]
            statement = dict(request=req["sha256"], root=f"Replay.{entry}Bridge", field=field, **row)
            if label == "F":
                statement.update(formula)
            if label == "B":
                statement["direction"] = "source-to-model"
            statements[label] = statement
            nodes.append(dict(row, statement=ref("statement", statement)))
        graph = dict(kind="graph", revision=1, request=req, nodes=nodes,
                     coverage=ref("coverage", contract["layers"]))
        for record in (request, graph):
            evidence.decode(canonical(record))
        evidence.check_plan(request, graph)
        plans[entry] = dict(request=request, graph=graph, statements=statements)
    return plans


def complete(plans, packet, report, checker):
    """Called only after BOTH inventories, staged files and packet have been rechecked."""
    require(report["packet"] == sha256(packet).hexdigest(), "R0 proof packet changed during replay")
    require(report["scope"] == "R0" and len(report["roots"]) == len(plans) > 0, "wrong replay scope")
    candidate = dict(payload=reference("proof", packet), checker=ref("checker", checker),
                     origin=ref("origin", "local M0 packet with consumer R0 composition"))
    results = {}
    for entry, root in zip(plans, report["roots"], strict=True):
        current = plans[entry]
        request, graph = current["request"], current["graph"]
        require(request["semantics"] == ref("semantics", dict(subject=report["subject"]))
                and request["trust"] == ref("trust", dict(checker=checker, axioms=["propext"]))
                and request["entry"] == entry and root["root"] == f"Replay.{entry}Bridge"
                and request["mapping"] == ref("mapping", report["build"]["mappings"][entry])
                and root["cases"] == current["statements"]["F"]["cases"], "stale R0 plan")
        links = dict(request=ref("request", request), graph=ref("graph", graph))
        submissions, findings = [], []
        for node in graph["nodes"]:
            label = node["claim"]
            statement = current["statements"][label]
            require(statement["root"] == root["root"] and node["statement"] == ref("statement", statement),
                    "wrong proof projection")
            # R0.Verified is one kernel-checked conjunction. No partial root
            # or generic success flag can be used as a substitute.
            key = dict(target=node["target"], claim=label)
            submissions.append(dict(key, candidates=[candidate]))
            outcomes = ["CHECKED"]
            findings.append(dict(key, outcomes=outcomes, reasons=evidence.reasons(label, outcomes)))
        bundle = dict(kind="bundle", revision=1, submissions=submissions, **links)
        audit = dict(subject=report["subject"], packet=report["packet"], root=root, checker=checker,
                     assumptions=evidence.REGISTRY["assumptions"], replay="make verify-source",
                     target=request["targets"][0]["target"], mode=request["mode"], open=[])
        disposition = evidence.disposition(graph, bundle, findings, [])
        decision = dict(kind="decision", revision=1, findings=findings, issues=[], disposition=disposition,
                        audit=ref("audit", audit), bundle=ref("bundle", bundle), **links)
        evidence.check_chain(request, graph, bundle, decision)
        require(disposition == "ACCEPTED", "incomplete R0 replay")
        results[entry] = dict(bundle=bundle, audit=audit, decision=decision)
    return results
