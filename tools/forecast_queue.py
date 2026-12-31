"""Report a forecast for the pinned, public queue. Never grant merge eligibility."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import predict_integration as prediction  # noqa: E402

# The local predictor represents both queue constraints and execution
# errors as blocked. Only these queue outcomes are publishable diagnostics.
QUEUE_BLOCKERS = frozenset({
    "queue_size", "duplicate_candidate", "invalid_ref", "reversed_dependency",
    "missing_or_ambiguous_merge_base", "already_integrated", "conflict", "empty_squash",
})


def forecast(base, repository, rows):
    if not rows:
        return dict(status="empty", advisory_only=True)
    candidates = []
    previous = 0
    for number, origin, branch, head, target in rows:
        if type(number) is not int or number <= previous or origin != repository or target != "main":
            return dict(status="blocked", advisory_only=True, reason="unsupported_queue")
        candidates.append((str(number), "refs/remotes/origin/" + branch, head))
        previous = number
    report = prediction.predict(Path.cwd(), ("refs/remotes/origin/main", base), candidates, check=True)
    if report["status"] == "predicted":
        return report
    if report["status"] == "blocked" and report["failure"]["reason"] in QUEUE_BLOCKERS:
        return report
    raise ValueError("FIFO prediction execution or preflight failed")


if __name__ == "__main__":
    try:
        report = forecast(sys.argv[1], sys.argv[2], json.load(sys.stdin))
    except ValueError:
        sys.exit("FIFO prediction failed. No forecast published.")
    # A conflict is a forecast outcome. The workflow reports it separately
    # from CI and must not emit a successful verification or approval.
    print(json.dumps(report, sort_keys=True))
    if report["status"] == "blocked":
        print("::warning::FIFO prediction blocked. Discard all provisional steps and inspect the report.")
