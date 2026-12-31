"""Report a forecast for the pinned, public queue. Never grant merge eligibility."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import predict_integration as prediction  # noqa: E402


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
    return prediction.predict(Path.cwd(), ("refs/remotes/origin/main", base), candidates, check=True)


if __name__ == "__main__":
    report = forecast(sys.argv[1], sys.argv[2], json.load(sys.stdin))
    # A conflict is a forecast outcome. The workflow reports it separately
    # from CI and must not emit a successful verification or approval.
    print(json.dumps(report, sort_keys=True))
    if report["status"] == "blocked":
        print("::warning::FIFO prediction blocked. Discard all provisional steps and inspect the report.")
