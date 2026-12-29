"""Run the S3.3 controls against the producer-free CLI in make check."""

import json
import shutil
import subprocess
from time import monotonic, time

from tools import evidence, trust, verification
from tools.repository import require


def recover(root, call, saved, cold_seconds):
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
    migrated = json.loads(call("migrate", "--trust", directory.name, "--from-store", saved.relative_to(root)))
    require(saved.read_bytes() == original and migrated["replay"] == saved.name, "migration changed history")
    args = ("evaluate", "--trust", directory.name, "--from-store", saved.parent.relative_to(root) / migrated["receipt"],
            "--action", "evaluate")
    backup = root / "backup"
    shutil.copytree(saved.parent, backup)
    start = monotonic()
    finding = json.loads(call(*args))
    duration = monotonic() - start
    require(finding == dict(migrated, operation="evaluate"), "evaluation changed scope")
    print(f"R0 offline sample in seconds. Stored replay {cold_seconds:.3f}, evaluation {duration:.3f}.", flush=True)

    def withheld(code, reason):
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
