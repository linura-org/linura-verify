"""Experimental R0 metadata for the local arithmetic consumer. No report import."""

from hashlib import sha256

from tools import evidence, r0, replay, repository
from tools.evidence import canonical, reference
from tools.repository import require

# Projections of the checked conjunctions. B runs from source to model.
ORIGIN = "local M0 packet with consumer R0 composition"
REPLAY = "python3 -I -B tools/verify.py replay --packet <packet>"
FIELDS = {"D": "domain", "T": "total", "S": "safe", "F": "functional", "E": "effectFree"}


def case_bytes(path):
    with path.open("rb") as stream:
        data = stream.read(4097)
    require(0 < len(data) <= 4096, "case file size")
    return data


def cases(path, entries):
    data = case_bytes(path)
    repository.scan_json(data, max_depth=3, max_string=32, ascii_only=False)
    value = repository.parse_json(data.decode("utf-8"), path, integer_only=True)
    require(type(value) is dict and set(value) == {"revision", *entries}
            and type(value["revision"]) is int and value["revision"] == 1, "unexpected case revision or keys")
    for entry in entries:
        check_cases(value[entry])
    return {entry: value[entry] for entry in entries}


def check_cases(rows):
    require(type(rows) is list and 1 <= len(rows) <= 16, "expected 1 to 16 cases per entry")
    previous = ()
    for row in rows:
        require(type(row) is list and len(row) == 3
                and all(type(n) is int and 0 <= n <= 255 for n in row), "expected three bytes")
        pair = tuple(row[:2])
        require(previous < pair, "duplicate or unordered case inputs")
        previous = pair


def check_witnesses(witnesses):
    require(type(witnesses) is dict and set(witnesses) == {"then", "else"}, "missing branch witness")
    for triple in witnesses.values():
        check_cases([triple])


def ref(kind, obj):
    return reference(kind, canonical(obj))


def projection(entry, req, row, formula):
    label = row["claim"]
    field = "mapping" if label == "B" else "model." + FIELDS[label]
    statement = dict(request=req["sha256"], root=f"Replay.{entry}Bridge", field=field, **row)
    if label == "F":
        statement.update(formula)
    if label == "B":
        statement["direction"] = "source-to-model"
    return statement


def plan(root, build, subject, checker, target, entries):
    """Construct the graph independently of any submitted packet or worker output."""
    registry = repository.read_json(root / "contracts/claims.json")
    repository.check_profiles(registry)
    require(registry["revision"] == 2 and registry == evidence.REGISTRY
            and repository.read_json(root / "contracts/evidence-v1.schema.json") == evidence.SCHEMA,
            "unrecognized registry or metadata schema")
    contract = repository.read_json(root / "contracts/arithmetic-v1.json", integer_only=True)
    clauses = cases(root / "contracts/source-cases.json", entries)
    require(set(entries) == set(registry["functions"]) == set(build["mappings"]), "wrong build entries")
    require(build["flags"] == r0.compiler_flags(target), "wrong target configuration")
    plans = {}
    for entry in entries:
        mapping = build["mappings"][entry]
        model = contract["models"][entry]
        check_witnesses(model["witnesses"])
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
            statement = projection(entry, req, row, formula)
            statements[label] = statement
            nodes.append(dict(row, statement=ref("statement", statement)))
        graph = dict(kind="graph", revision=1, request=req, nodes=nodes,
                     coverage=ref("coverage", contract["layers"]))
        for record in (request, graph):
            evidence.decode(canonical(record))
        evidence.check_plan(request, graph)
        plans[entry] = dict(request=request, graph=graph, statements=statements)
    return plans


def check_root(row, entry, clauses):
    expected = dict(root=f"Replay.{entry}Bridge", model=f"Fixtures.{entry}Model",
                    spec=f"Fixtures.{entry}", witnesses=f"Fixtures.{entry}Cases", cases=clauses)
    require(type(row) is dict and replay.allowed_axioms(row.get("axioms"))
            and canonical(row) == canonical(dict(expected, axioms=row["axioms"])),
            "unexpected R0 proof inventory")


def complete(root_dir, plans, packet, report, checker, target, entries):
    """Reconstruct the original plans from the fresh replay before projecting its roots."""
    require(report["packet"] == sha256(packet).hexdigest(), "R0 proof packet changed during replay")
    require(report["scope"] == "R0" and len(report["roots"]) == len(entries) > 0, "wrong replay scope")
    actual = plan(root_dir, report["build"], report["subject"], checker, target, entries)
    require(canonical(actual) == canonical(plans), "stale R0 plan")
    candidate = dict(payload=reference("proof", packet), checker=ref("checker", checker),
                     origin=ref("origin", ORIGIN))
    results = {}
    for entry, root in zip(entries, report["roots"], strict=True):
        current = actual[entry]
        request, graph = current["request"], current["graph"]
        check_root(root, entry, current["statements"]["F"]["cases"])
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
                     assumptions=evidence.REGISTRY["assumptions"], replay=REPLAY,
                     target=request["targets"][0]["target"], mode=request["mode"], open=[])
        decision = evidence.derive_decision(request, graph, bundle, audit=ref("audit", audit),
                                            findings=findings, issues=[])
        require(decision["disposition"] == "ACCEPTED", "incomplete R0 replay")
        results[entry] = dict(bundle=bundle, audit=audit, decision=decision)
    return results
