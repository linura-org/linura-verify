"""Run the S3.3 controls against the producer-free CLI in make check."""

import json
import shutil
import subprocess
from time import time

from tools import evidence, trust, verification
from tools.benchmark import phase
from tools.repository import require


def recover(root, call, saved, context):
    original = saved.read_bytes()
    identifiers = verification.explain(saved)
    now = int(time())
    policy = dict(format=trust.FORMAT, checker=identifiers["checker"], plan=identifiers["plan"],
                  valid_from=now - 60, expires=now + 3600, epoch=1, revoked=[])
    directory = root / "consumer"
    proposal = root / "reviewed-policy.json"

    def activate(previous):
        proposal.write_bytes(evidence.canonical(policy))
        result = json.loads(call("activate", "--trust", directory.name, "--policy", proposal.name,
                                 "--previous-epoch", str(previous)))
        require(result["epoch"] == policy["epoch"] and result["policy"] == trust.digest(proposal.read_bytes()),
                "wrong active policy")

    activate(0)
    with phase("r0.migrate", **context):
        migrated = json.loads(call("migrate", "--trust", directory.name, "--from-store", saved.relative_to(root)))
    require(saved.read_bytes() == original and migrated["replay"] == saved.name, "migration changed history")
    args = ("evaluate", "--trust", directory.name, "--from-store", saved.parent.relative_to(root) / migrated["receipt"],
            "--action", "evaluate")
    backup = root / "backup"
    shutil.copytree(saved.parent, backup)
    with phase("r0.evaluate", **context):
        finding = json.loads(call(*args))
        require(finding == dict(migrated, operation="evaluate"), "evaluation changed scope")

    def withheld(code, reason):
        with phase("r0.deny." + reason.lower(), **context):
            try:
                call(*args)
            except subprocess.CalledProcessError as exc:
                error = dict(format=verification.FORMAT, operation="error", reason=reason)
                require(exc.returncode == code and exc.output == evidence.canonical(error), "wrong recovery failure")
            else:
                raise ValueError("obsolete receipt passed")

    # Perturb only disposable copies after the successful decision. The
    # receipt and the externally approved plan remain fixed throughout.
    proof, = saved.parent.glob("proof-*.json")
    for target, reason in ((root / "tools/trust.py", "PLAN_MISMATCH"), (proof, "INVALID_INPUT_OR_EVIDENCE")):
        prior = target.read_bytes()
        try:
            target.write_bytes(prior + b"\n")
            withheld(2, reason)
        finally:
            target.write_bytes(prior)

    policy["epoch"] = 2
    activate(1)
    withheld(2, "STALE_RECEIPT")
    policy.update(epoch=3, revoked=[policy["checker"]])
    activate(2)
    saved.parent.rename(root / "retired")
    backup.rename(saved.parent)
    withheld(2, "REVOKED")
    # Compare historical policy files only after actual evaluation refused
    # the revoked checker. Inspection must leave the saved report untouched.
    before = saved.parent / f"policy-{migrated['policy']}.json"
    manifest = saved.relative_to(root)
    comparison = json.loads(call("diff", manifest, manifest, "--before-policy", before.relative_to(root),
                                 "--after-policy", proposal.name))
    explanation = json.loads(call("explain", manifest, "--policy", proposal.name))
    require(comparison["trust_paths"]["changes"]["checker"]["after"]["state"] == "revoked"
            and explanation["trust_paths"]["facts"]["checker"]["state"] == "revoked"
            and all(row["change_kind"] == "review_required" and not row["evidence_changed"]
                    for row in comparison["entries"].values()), "historical revocation hidden")
    # Simulate the end of the validity window without sleeping or changing
    # the host clock. The active file and its directory are disposable.
    active = directory / "current.json"
    active.write_bytes(evidence.canonical(dict(policy, epoch=4, revoked=[], expires=now)))
    withheld(5, "TRUST_EXPIRED_OR_NOT_YET_VALID")
    active.rename(directory / "unavailable")
    withheld(5, "TRUST_MISSING")
    require(saved.read_bytes() == original, "history changed during recovery")
    print("Q12 Q16 Q20 passed. Changed checker, packet, epoch, revocation, expiry and missing trust "
          "all blocked reuse.", flush=True)
