"""Generate synthetic release diagnostics in a new directory. No test evidence."""

from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import release_coverage as coverage  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.trust import digest  # noqa: E402


def example():
    inventory, labels = coverage.inventory()
    scopes, observations = [], []
    for target in ("alpha", "beta"):
        context = {k: digest(canonical([target, k])) for k in coverage.DIGESTS}
        context.update(profile="example", revision="a" * 40, target=target)
        scope = coverage.scope_id(context)
        controls = {}
        for label in labels:
            result = f"synthetic observation for {target} {label}"
            binding = dict(input=digest(canonical([target, label])), procedure=digest(canonical(label)))
            controls[label] = dict(**binding, result=digest(result.encode("ascii")))
            observations.append(dict(scope=scope, label=label, **binding, observation=result))
        scopes.append(dict(context=context, controls=controls))
    plan = dict(format=coverage.PLAN, inventory=inventory, scopes=scopes)
    pin = digest(canonical(plan))
    return plan, dict(format=coverage.OBSERVATIONS, plan=pin, rows=observations)


def synthetic_outputs(observations):
    """Test fixture only. Never derive real retained evidence from observations."""
    rows = {}
    for row in observations["rows"]:
        rows.setdefault(coverage.key(row), dict(scope=row["scope"], label=row["label"], output=row["observation"]))
    return dict(format=coverage.EVIDENCE, plan=observations["plan"], rows=list(rows.values()))


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    directory.mkdir(mode=0o700)
    plan, observations = example()
    (directory / "plan.json").write_bytes(canonical(plan))
    (directory / "observations.json").write_bytes(canonical(observations))
    (directory / "evidence.json").write_bytes(canonical(synthetic_outputs(observations)))
    print(observations["plan"])
