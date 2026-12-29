"""Consumer-owned replay report checks. No report loaded from a producer or a prior run."""

from hashlib import sha256
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.repository import require, scan_json, unique_object

ROOTS = (("Replay.credit", "Fixtures.creditModel", True),
         ("Replay.remaining", "Fixtures.remainingModel", True),
         ("Replay.refutation", "Fixtures.badGuard", False))


def summarize(required, proved, refuted, findings):
    """Apply disposition precedence to already checked, scope-qualified keys."""
    if not required or (proved | refuted) - required:
        return "INVALID"
    if findings - {"unsupported", "open"} or proved & refuted:
        return "INVALID"
    if refuted:
        return "REFUTED"
    if "unsupported" in findings:
        return "UNSUPPORTED"
    if "open" in findings or proved != required:
        return "INCONCLUSIVE"
    return "ACCEPTED"


def identity(inputs):
    return sha256(json.dumps({key: sha256(value).hexdigest() for key, value in inputs.items()},
                             sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def allowed_axioms(axioms):
    return axioms in ([], ["propext"])


def check_quarantine(incident):
    require(not incident.exists() and not incident.is_symlink(), "M0 policy quarantined")


def reconcile(rows, packet, policy, store):
    """Compare Safe(p) only within this replay and the same local model universe."""
    require(isinstance(rows, list) and 0 < len(rows) <= 32, "missing or excessive findings")
    seen = {}
    observed = []
    conflicts = set()
    for row in rows:
        require(type(row) is dict and set(row) == {"root", "model", "safe", "axioms"},
                "malformed replay finding")
        root, model, safe = row["root"], row["model"], row["safe"]
        require(type(root) is str and type(model) is str and type(safe) is bool
                and allowed_axioms(row["axioms"]), "invalid replay finding")
        if seen.setdefault(model, safe) != safe:
            conflicts.add(model)
        observed.append((root, model, safe))

    incident = store / policy
    if conflicts:
        require(store.resolve() == store and not incident.is_symlink(), "redirected quarantine")
        incident.mkdir(parents=True, exist_ok=True, mode=0o700)
        # A directory alone blocks subsequent use even if recording is interrupted.
        with TemporaryDirectory(dir=incident) as tmp:
            path = Path(tmp)
            (path / "packet.json").write_bytes(packet)
            (path / "findings.json").write_text(json.dumps(rows, sort_keys=True), encoding="ascii")
            (path / "reason").write_text("INVALID PROOF_AND_REFUTATION\n", encoding="ascii")
            path.rename(incident / ("case-" + path.name))
        raise ValueError("INVALID PROOF_AND_REFUTATION: quarantined M0 policy")
    check_quarantine(incident)
    require(tuple(observed) == ROOTS, "wrong statements or missing replay findings")
    return {model: "PROVED" if safe else "REFUTED" for model, safe in seen.items()}


def read_inventory(work):
    with (work / "inventory.json").open("rb") as stream:
        raw = stream.read(8193)
    require(0 < len(raw) <= 8192, "missing or oversized inventory")
    scan_json(raw, max_depth=8, max_string=256, ascii_only=True)
    return json.loads(raw.decode("ascii"), object_pairs_hook=unique_object)


def audit(work, packet, policy, store, *, tests=False):
    rows = read_inventory(work)
    safety = reconcile(rows, packet, policy, store)
    if tests:
        # Inject a disagreement *after* checking. Never add a false theorem or a test axiom.
        refutation = rows[-1]
        with TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve()
            try:
                reconcile(rows + [dict(refutation, safe=True)], packet, policy, scratch)
            except ValueError as exc:
                require("PROOF_AND_REFUTATION" in str(exc), "expected a checked conflict")
            else:
                raise ValueError("conflicting replay passed")
            saved, = (scratch / policy).glob("case-*/packet.json")
            require(saved.read_bytes() == packet, "lost conflicting evidence")
        print("Q11: real refutation, injected disagreement quarantined", flush=True)
    print("M0 inventory " + json.dumps(dict(policy=policy, packet=sha256(packet).hexdigest(),
                                            roots=rows, safety=safety), sort_keys=True), file=sys.stderr, flush=True)
