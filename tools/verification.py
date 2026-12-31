"""Offline R0 operations and diagnostic contract review."""

from hashlib import sha256
import json
from pathlib import Path
import platform
import re
from tempfile import TemporaryDirectory

from tools import evidence, native, r0, repository, source_decision, storage
from tools import trust_paths
from tools import trust as policy_io
from tools.evidence import canonical
from tools.replay import check_quarantine
from tools.repository import require
from tools.source_decision import ref

FORMAT = "linura-verify.local/v1"
MATRIX_FORMAT = "linura-verify.guarantees/v1"
STATUS = {"INVALID": 2, "REFUTED": 3, "UNSUPPORTED": 4, "INCONCLUSIVE": 5, "ACCEPTED": 0}


def _platform():
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise NotImplementedError("unsupported replay host")


def plan():
    """Plan without accessing a packet or extracting Lean."""
    _platform()
    plans, evaluations = native.check("plan-source", diagnostics=False)
    require(evaluations is None, "unexpected replay during planning")
    return validate_snapshot(dict(format=FORMAT, operation="plan", plans=plans))


def replay(packet=None, *, expected_plan=None, store=None, from_store=None):
    """Check a proof against the checkout. Use evaluate to enforce the active policy."""
    _platform()
    require(packet is None or from_store is None, "multiple packet sources")
    expected = None
    if expected_plan is not None:
        snapshot = inspect_snapshot(expected_plan)
        require(snapshot["operation"] == "plan", "expected a planning snapshot")
        expected = canonical(snapshot["plans"])
    return _replay(packet, expected, store, from_store)


def _stored(receipt):
    root = storage.directory(receipt.parent)
    saved = inspect_snapshot(receipt)
    require(saved["operation"] == "replay" and receipt.name == storage.manifest_name(canonical(saved)),
            "wrong stored replay identity")
    digest = saved["evaluations"][native.ENTRIES[0]]["audit"]["packet"]
    return saved, root / f"proof-{digest}.json"


def _replay(packet, expected, store, from_store):
    if from_store is not None:
        saved, path = _stored(Path(from_store).absolute())
        native.check_expected_plan(saved["plans"], expected)
        expected = canonical(saved["plans"])
    else:
        path = native.PACKET if packet is None else Path(packet).absolute()
    data = native.read_packet(path)
    if from_store is not None:
        _check_packet(saved, data)
    envelope = json.loads(data, object_pairs_hook=repository.unique_object)
    require(type(envelope) is dict and set(envelope) == {"format", "terms"}
            and envelope["format"] == "m0-proof-terms/1" and type(envelope["terms"]) is list,
            "expected a local M0 packet")
    plans, evaluations = native.check("verify-source", packet_path=path, expected_plans=expected, diagnostics=False)
    native.check_expected_plan(plans, expected)
    report = validate_snapshot(dict(format=FORMAT, operation="replay", plans=plans, evaluations=evaluations))
    _check_packet(report, data)
    if from_store is not None:
        require(canonical(report) == canonical(saved), "stored and fresh replay differ")
    if store is not None:
        manifest = canonical(report)
        require(len(manifest) <= evidence.MAX_RECORD, "oversized replay")
        storage.commit(store, data, manifest)
    return report


def _check_packet(report, data):
    digest = sha256(data).hexdigest()
    proof = evidence.reference("proof", data)
    for item in report["evaluations"].values():
        require(item["audit"]["packet"] == digest
                and item["bundle"]["submissions"][0]["candidates"][0]["payload"] == proof,
                "changed proof packet")


def _check_plan(entry, item):
    require(set(item) == {"request", "graph", "statements"}, "wrong plan fields")
    request, graph, statements = item["request"], item["graph"], item["statements"]
    identity = evidence.record_ref("request", request)
    evidence.record_ref("graph", graph)
    require(request["entry"] == entry and request["profile"] == "R0"
            and [row["target"] for row in request["targets"]] == [native.HOST], "wrong scope")
    require(graph["request"] == identity, "stale request")
    keys = evidence.check_plan(request, graph)
    require(set(statements) == {label for _, label in keys}, "missing or extra statements")
    formula = {name: statements["F"][name] for name in ("profile", "spec", "witnesses", "cases")}
    source_decision.check_cases(formula["cases"])
    source_decision.check_witnesses(formula["witnesses"])
    require(graph["coverage"] == ref("coverage", r0.LAYERS), "wrong layer coverage")
    require(formula["spec"] == f"Fixtures.{entry}" and formula["profile"] == "arithmetic/v1"
            and ref("contract", formula) == request["contract"], "wrong contract")
    for node in graph["nodes"]:
        row = {key: node[key] for key in ("target", "claim", "requires", "assumptions")}
        expected = source_decision.projection(entry, identity, row, formula)
        require(expected == statements[row["claim"]] and ref("statement", expected) == node["statement"],
                "wrong statement")
    return request, graph, formula


def _check_result(entry, item, request, graph, formula):
    require(set(item) == {"bundle", "audit", "decision"}, "wrong result fields")
    audit, decision, bundle = item["audit"], item["decision"], item["bundle"]
    evidence.check_chain(request, graph, bundle, decision)
    require(decision["disposition"] == "ACCEPTED" and decision["audit"] == ref("audit", audit),
            "inconsistent evaluation")
    require(set(audit) == {"subject", "packet", "root", "checker", "assumptions", "replay", "target", "mode", "open"}
            and audit["mode"] == "experimental" and audit["target"] == native.HOST
            and audit["open"] == [] and audit["replay"] == source_decision.REPLAY, "wrong audit scope")
    registry = dict(evidence.REGISTRY, assumptions=audit["assumptions"])
    repository.check_profiles(registry)
    require(request["policy"] == ref("policy", registry), "wrong assumption inventory")
    for field in ("packet", "subject", "checker"):
        require(isinstance(audit[field], str) and re.fullmatch(r"[0-9a-f]{64}", audit[field]),
                f"wrong {field} identity")
    require(request["semantics"] == ref("semantics", dict(subject=audit["subject"]))
            and request["trust"] == ref("trust", dict(checker=audit["checker"], axioms=["propext"])),
            "unbound audit")
    source_decision.check_root(audit["root"], entry, formula["cases"])
    candidates = [row["candidates"] for row in bundle["submissions"]]
    require(len(candidates[0]) == 1 and all(group == candidates[0] for group in candidates)
            and candidates[0][0]["checker"] == ref("checker", audit["checker"])
            and candidates[0][0]["origin"] == ref("origin", source_decision.ORIGIN),
            "wrong packet, origin or checker")
    return audit["packet"], candidates[0][0]["payload"]


def validate_snapshot(report):
    """Check the shape and internal links of a diagnostic snapshot. This cannot establish proof validity."""
    try:
        return _validate_snapshot(report)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("malformed snapshot") from exc


def _validate_snapshot(report):
    kind = report["operation"]
    require(report["format"] == FORMAT and kind in ("plan", "replay"), "unknown snapshot format")
    fields = {"format", "operation", "plans"}
    if kind == "replay":
        fields.add("evaluations")
        require(set(report["evaluations"]) == set(native.ENTRIES), "incomplete replay")
    require(set(report) == fields and set(report["plans"]) == set(native.ENTRIES), "incomplete snapshot")
    contexts = []
    for entry in native.ENTRIES:
        request, graph, formula = _check_plan(entry, report["plans"][entry])
        context = [request[key] for key in ("semantics", "targets", "trust", "policy")]
        context.append(graph["coverage"])
        if kind == "replay":
            context.extend(_check_result(entry, report["evaluations"][entry], request, graph, formula))
        contexts.append(canonical(context))
    require(len(set(contexts)) == 1, "mixed replay contexts")
    return report


def inspect_snapshot(path):
    """Read a diagnostic snapshot for inspection or comparison, never as proof."""
    return validate_snapshot(_read_report(path))


def _read_report(path):
    return policy_io.read_record(path, evidence.MAX_RECORD, "report")


def _matrix_driver(report):
    require(report.get("format") == MATRIX_FORMAT, "unknown review format")
    try:
        from tools import i4
    except ImportError as exc:
        raise native.MissingPrerequisite("I4 review modules are unavailable") from exc
    return i4


def _plan_id(plans):
    return policy_io.digest(canonical(dict(format=FORMAT, operation="plan", plans=plans)))


# Local readings of the two validated arithmetic/v1 specification names.
# A saved report cannot supply its own formula, domain or layer labels.
_READINGS = {"Fixtures.credit": "min(255, used + amount)",
             "Fixtures.remaining": "max(0, balance - debit)"}


def _guarantee(item):
    """Describe the requested theorem, independently of any recorded result."""
    request, statements = item["request"], item["statements"]
    target, = request["targets"]
    formula = statements["F"]
    return dict(target=target["target"], configuration=target["configuration"], profile=request["profile"],
                request=item["graph"]["request"], source=request["source"], mapping=request["mapping"],
                model=request["model"], contract=request["contract"], semantics=request["semantics"],
                policy=request["policy"], trust=request["trust"],
                root=formula["root"], spec=formula["spec"], direction=statements["B"]["direction"],
                domain=[[0, 255], [0, 255]], witnesses=formula["witnesses"], layers=dict(r0.LAYERS),
                requirement="With adequate resources, interpreted source must terminate and return "
                            f"{_READINGS[formula['spec']]} without arithmetic faults or external events.")


def _paths(snapshot, path):
    policy = policy_io.read_policy(path) if path is not None else None
    if policy is not None:
        _approved(policy, snapshot["plans"])
    return trust_paths.inventory(snapshot, _plan_id(snapshot["plans"]), policy)


def explain(path, *, policy=None):
    """Inspect recorded R0 guarantees and trust paths or a multi-target contract revision."""
    snapshot = _read_report(path)
    if snapshot.get("format") != FORMAT:
        require(policy is None, "policies require R0 snapshots")
        return _matrix_driver(snapshot).explain(snapshot)
    validate_snapshot(snapshot)
    entries = {}
    for entry, item in snapshot["plans"].items():
        rows = []
        result = snapshot.get("evaluations", {}).get(entry)
        for i, node in enumerate(item["graph"]["nodes"]):
            statement = item["statements"][node["claim"]]
            reasons = result["decision"]["findings"][i]["reasons"] if result else ["PLANNED"]
            rows.append(dict(claim=node["claim"], field=statement["field"], requires=node["requires"],
                             assumptions=node["assumptions"], reasons=reasons, statement=node["statement"]))
        entries[entry] = dict(claims=rows, cases=item["statements"]["F"]["cases"], guarantee=_guarantee(item))
        if result:
            entries[entry]["assumptions"] = result["audit"]["assumptions"]
            entries[entry]["root"] = result["audit"]["root"]
            entries[entry]["packet"] = result["audit"]["packet"]
    report = dict(format=FORMAT, operation="explain", source=snapshot["operation"], entries=entries,
                  plan=_plan_id(snapshot["plans"]), diagnostic_only=True,
                  trust_paths=_paths(snapshot, policy))
    if "evaluations" in snapshot:
        report["checker"] = snapshot["evaluations"][native.ENTRIES[0]]["audit"]["checker"]
    return report


def _changes(before, after):
    return {k: dict(before=before.get(k), after=after.get(k))
            for k in sorted(before.keys() | after.keys()) if before.get(k) != after.get(k)}


def _trust_changes(results, nodes):
    # No recorded inventory on a plan. Never infer an empty set of premises.
    if not all(results):
        return None, None
    left, right = (item["audit"] for item in results)
    assumptions = _changes(left["assumptions"], right["assumptions"])
    for key, change in assumptions.items():
        change["claims"] = [node["claim"] for node in nodes if key in node["assumptions"]]
    before, after = (set(audit["root"]["axioms"]) for audit in (left, right))
    axioms = dict(added=sorted(after - before), removed=sorted(before - after)) if before != after else {}
    return assumptions, axioms


def _change_kind(a, b, results, assumptions, axioms):
    # Exact equality of the whole plan is necessary for an evidence-only
    # change. A stable root name or the same finite cases would be too weak.
    if a != b or assumptions or axioms:
        return "review_required"
    if results[0] == results[1]:
        return "unchanged"
    return "evidence_only" if all(results) else "recording"


def diff(before, after, *, check_implication=False, check_conformance=False, objects=None,
         expect_before=None, expect_after=None, before_policy=None, after_policy=None):
    """Compare R0 snapshots or two contract matrices. Only matrices support fresh implication checks."""
    left, right = _read_report(before), _read_report(after)
    require(left.get("format") == right.get("format"), "incompatible report formats")
    require((before_policy is None) == (after_policy is None), "supply both policy snapshots")
    require(before_policy is None or left.get("format") == FORMAT, "policies require R0 snapshots")
    history = any(x is not None for x in (objects, expect_before, expect_after))
    require(not check_conformance or history, "conformance requires authenticated history")
    require(not history or left.get("format") == MATRIX_FORMAT, "history requires contract matrices")
    if left.get("format") != FORMAT:
        i4 = _matrix_driver(left)
        if check_implication or history:
            _platform()
        if history:
            try:
                from tools import i5
            except ImportError as exc:
                raise native.MissingPrerequisite("I5 review modules are unavailable") from exc
            identity = i5.authenticate(left, right, objects=objects, expect_before=expect_before,
                                       expect_after=expect_after, check_conformance=check_conformance)
        report = i4.compare(left, right, checked=check_implication)
        if history:
            require(identity["model"] == i5.model(), "historical semantics changed during comparison")
            report["history"] = identity
            require(len(canonical(report)) <= evidence.MAX_RECORD, "oversized history report")
        return report
    require(not check_implication, "historical R0 snapshots cannot prove implication")
    validate_snapshot(left)
    validate_snapshot(right)
    paths = trust_paths.compare(_paths(left, before_policy), _paths(right, after_policy))
    policy_changed = "policy" in paths["changes"]
    # A supplied policy can revoke a different proof of the same statement.
    withdrawn = any("revoked" in (row["before"]["state"], row["after"]["state"])
                    for key, row in paths["changes"].items() if key in ("checker", "plan", "packet"))
    entries = {}
    for entry in native.ENTRIES:
        a, b = (snapshot["plans"][entry] for snapshot in (left, right))
        scope = _changes(a["request"], b["request"])
        if a["graph"]["coverage"] != b["graph"]["coverage"]:
            scope["coverage"] = dict(before=a["graph"]["coverage"], after=b["graph"]["coverage"])
        invalidated = [x["claim"] for x, y in zip(a["graph"]["nodes"], b["graph"]["nodes"], strict=True)
                       if x["statement"] != y["statement"]]
        old, new = (item["statements"]["F"] for item in (a, b))
        results = [snapshot.get("evaluations", {}).get(entry) for snapshot in (left, right)]
        assumptions, axioms = _trust_changes(results, a["graph"]["nodes"])
        target, = a["request"]["targets"]
        kind = _change_kind(a, b, results, assumptions, axioms)
        entries[entry] = dict(target=target["target"], root=old["root"], scope_changes=scope,
                              change_kind="review_required" if policy_changed or withdrawn else kind,
                              policy_changed=policy_changed,
                              implication="unproved", changed=list(scope), invalidated=invalidated,
                              evidence_changed=results[0] != results[1],
                              assumption_changes=assumptions, axiom_changes=axioms,
                              changed_assumptions=None if assumptions is None else list(assumptions),
                              witness_changes=_changes(old["witnesses"], new["witnesses"]),
                              removed=[x for x in old["cases"] if x not in new["cases"]],
                              added=[x for x in new["cases"] if x not in old["cases"]])
    return dict(format=FORMAT, operation="diff", entries=entries, diagnostic_only=True,
                before=left["operation"], after=right["operation"],
                trust_paths=paths)


def qualify(packet=None, *, expected_plan=None, from_store=None):
    """Report the local qualification gap. No qualified matrix exists for R0."""
    return qualification_gaps(replay(packet, expected_plan=expected_plan, from_store=from_store))


def qualification_inventory():
    """Read the reviewed matrix and check each case assignment and gate."""
    root = native.ROOT

    def read(path):
        return (root / path).read_text(encoding="utf-8")

    matrix = read("docs/qualification.md")
    _, owners = repository.check_mapping(read("ARCHITECTURE.md"), read("ROADMAP.md"), matrix)
    return matrix, owners


def qualification_gaps(snapshot):
    """Report unqualified release requirements. Cannot grant qualification."""
    _, owners = qualification_inventory()
    decisions = {entry: evidence.record_ref("decision", row["decision"])
                 for entry, row in snapshot["evaluations"].items()}
    return dict(format=FORMAT, operation="qualify", disposition="INCONCLUSIVE",
                reason="NO_QUALIFIED_MATRIX", replayed=decisions, pending_cases=owners,
                pending_gates=list(repository.RELEASE_GATES))


def activate(*, trust, policy, previous_epoch):
    """Install a consumer-reviewed policy in a separate private directory."""
    _platform()
    active = policy_io.activate(trust=trust, policy=policy, previous_epoch=previous_epoch)
    return dict(format=FORMAT, operation="activate", **active)


def check_policy_report(report, *, operation, from_store=None):
    """A transport success must name the complete scope and the intended receipt."""
    fields = {"format", "operation", "epoch", "policy"}
    require(report.get("format") == FORMAT and report.get("operation") == operation
            and type(report.get("epoch")) is int and 0 < report["epoch"] <= policy_io.MAX_EPOCH
            and policy_io.identity(report.get("policy")), "incomplete policy result")
    if operation in ("migrate", "evaluate"):
        fields.update(("action", "mode", "receipt", "replay"))
        require(report.get("mode") == "experimental" and report.get("action") == "evaluate",
                "unexpected evaluation scope")
        for field in ("receipt", "replay"):
            require(type(report.get(field)) is str and re.fullmatch(field + r"-[0-9a-f]{64}\.json", report[field]),
                    "incorrect evaluation identity")
        if operation == "evaluate":
            require(Path(from_store).name == report["receipt"], "wrong evaluation receipt")
    require(set(report) == fields, "unexpected policy fields")


def _approved(policy, plans):
    if policy["plan"] != _plan_id(plans):
        raise native.PlanMismatch("unapproved plan")
    trust = ref("trust", dict(checker=policy["checker"], axioms=["propext"]))
    if any(item["request"]["trust"] != trust for item in plans.values()):
        raise policy_io.Denied("CHECKER_MISMATCH")


def _link(path):
    """Read one v2 link. An ancestor can never select a reader, policy or path."""
    data = policy_io.read_record(path, 2048, "receipt", digits=19)
    require(set(data) == {"format", "action", "epoch", "policy", "previous", "replay"}
            and data["format"] == policy_io.RECEIPT and data["action"] == "evaluate"
            and type(data["epoch"]) is int and 0 < data["epoch"] <= policy_io.MAX_EPOCH
            and policy_io.identity(data["policy"]) and policy_io.identity(data["replay"])
            and type(data["previous"]) is str and re.fullmatch(r"(replay|receipt)-[0-9a-f]{64}\.json", data["previous"])
            and path.name == f"receipt-{policy_io.digest(canonical(data))}.json", "invalid receipt")
    archive = policy_io.read_policy(path.parent / f"policy-{data['policy']}.json")
    require(policy_io.digest(canonical(archive)) == data["policy"] and archive["epoch"] == data["epoch"],
            "wrong historical policy")
    saved, proof = _stored(path.parent / f"replay-{data['replay']}.json")
    _approved(archive, saved["plans"])
    return data, saved, proof


def _candidate(path):
    if path.name.startswith("receipt-"):
        receipt, saved, proof = _link(path)
        source = path.parent / receipt["previous"]
        if source.name.startswith("receipt-"):
            previous, _, prior_proof = _link(source)
            require(previous["epoch"] < receipt["epoch"], "wrong predecessor epoch")
        else:
            _, prior_proof = _stored(source)
        require(prior_proof == proof, "wrong predecessor proof")
        return receipt, saved, proof
    saved, proof = _stored(path)
    return None, saved, proof


def migrate(*, trust, from_store):
    """Recheck historical proof bytes and publish a new linked evaluation receipt."""
    return _evaluate(trust, from_store, "evaluate", migrate=True)


def evaluate(*, trust, from_store, action):
    """Repeat a policy-bound experimental evaluation at the point of use."""
    return _evaluate(trust, from_store, action, migrate=False)


def _evaluate(trust, from_store, action, *, migrate):
    _platform()
    require(action == "evaluate", "unsupported action")
    path = Path(from_store).absolute()
    authority = Path(trust).absolute()
    require(not path.parent.is_relative_to(authority) and not authority.is_relative_to(path.parent),
            "trust and evidence must be separate")
    with policy_io.current(authority) as policy:
        pin = policy_io.digest(canonical(policy))

    root = storage.directory(path.parent)
    prior, saved, proof = _candidate(path)
    if not migrate:
        require(prior is not None, "migration required")
        if prior["policy"] != pin:
            raise policy_io.Denied("STALE_RECEIPT")
    elif prior is not None:
        require(prior["epoch"] < policy["epoch"], "migration requires a newer epoch")
    packet = native.read_packet(proof)
    policy_io.eligible(policy, policy_io.digest(packet))
    _check_packet(saved, packet)

    with TemporaryDirectory() as tmp:
        snapshot = Path(tmp).resolve()
        native.copy_inputs(snapshot, native.CONSUMER_INPUTS)
        manifest = _fresh_manifest(policy, proof, packet, saved, migrate)
        receipt = dict(format=policy_io.RECEIPT, action=action, epoch=policy["epoch"], policy=pin,
                       previous=path.name if migrate else prior["previous"], replay=policy_io.digest(manifest))
        name = f"receipt-{policy_io.digest(canonical(receipt))}.json"
        if migrate:
            storage.commit(root, packet, manifest)
            storage.publish(root / f"policy-{pin}.json", canonical(policy))
        else:
            require(name == path.name, "changed receipt")
        # The proof worker holds no lock. Rotation during replay invalidates this run.
        with policy_io.current(authority, prior=policy, packet=policy_io.digest(packet)):
            require(_candidate(path) == (prior, saved, proof) and native.read_packet(proof) == packet,
                    "changed evidence")
            native.check_snapshot(snapshot, native.CONSUMER_INPUTS)
            model = native.model_policy(snapshot, snapshot / "lean")
            check_quarantine(native.ROOT / "target/quarantine" / model)
            if migrate:
                storage.publish(root / name, canonical(receipt))
            policy_io.eligible(policy, policy_io.digest(packet))
            return dict(format=FORMAT, operation="migrate" if migrate else "evaluate",
                        action=action, mode="experimental", epoch=policy["epoch"], policy=pin,
                        receipt=name, replay=storage.manifest_name(manifest))


def _fresh_manifest(policy, proof, packet, saved, migrate):
    # Only the packet crosses a semantic migration. Rebuild the request from
    # the consumer's current checkout and require the independently pinned plan.
    approved = plan()["plans"]
    _approved(policy, approved)
    if not migrate:
        native.check_expected_plan(saved["plans"], canonical(approved))
    fresh = _replay(proof, canonical(approved), None, None)
    _check_packet(fresh, packet)
    manifest = canonical(fresh)
    require(len(manifest) <= evidence.MAX_RECORD, "oversized replay")
    if not migrate:
        require(manifest == canonical(saved), "stored and fresh replay differ")
    return manifest
