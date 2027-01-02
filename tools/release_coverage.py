"""Compare a release checklist with offline observations. Never authorize a release."""

import argparse
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import evidence, repository, trust, verification  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402

PLAN = "linura-verify.release-plan/v1"
OBSERVATIONS = "linura-verify.release-observations/v1"
EVIDENCE = "linura-verify.release-evidence/v1"
REPORT = "linura-verify.release-coverage/v1"
MAX_SCOPES = 16
DIGESTS = ("artifact", "checker", "toolchain", "configuration", "environment", "policy", "plan")


def inventory():
    matrix, owners = verification.qualification_inventory()
    labels = sorted([case for group in owners.values() for case in group] + list(repository.RELEASE_GATES))
    return trust.digest(canonical(dict(matrix=matrix, owners=owners))), labels


def scope_id(context):
    """Identify a complete release configuration, including its replay plan."""
    require(type(context) is dict and set(context) == {"revision", "profile", "target", *DIGESTS}
            and all(trust.identity(context[k]) for k in DIGESTS)
            and type(context["revision"]) is str and re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", context["revision"])
            and all(type(context[k]) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+/-]{0,95}", context[k])
                    for k in ("profile", "target")), "invalid release context")
    return trust.digest(canonical(context))


def requirements(plan, current, labels):
    require(set(plan) == {"format", "inventory", "scopes"} and plan["format"] == PLAN
            and plan["inventory"] == current and type(plan["scopes"]) is list
            and 0 < len(plan["scopes"]) <= MAX_SCOPES, "stale or malformed release plan")
    expected = {}
    for item in plan["scopes"]:
        require(type(item) is dict and set(item) == {"context", "controls"}, "incomplete scope")
        scope = scope_id(item["context"])
        controls = item["controls"]
        require(scope not in expected and type(controls) is dict and set(controls) == set(labels),
                "duplicate scope or incomplete controls")
        for rule in controls.values():
            require(type(rule) is dict and set(rule) == {"input", "procedure", "result"}
                    and all(map(trust.identity, rule.values())), "invalid release control")
        expected[scope] = controls
    return expected


def evidence_rows(data, pin, labels):
    require(type(data) is dict and set(data) == {"format", "plan", "rows"} and data["format"] == EVIDENCE
            and data["plan"] == pin and type(data["rows"]) is list
            and len(data["rows"]) <= len(labels) * MAX_SCOPES, "wrong release evidence")
    found = {}
    for row in data["rows"]:
        require(type(row) is dict and set(row) == {"scope", "label", "output"}
                and trust.identity(row["scope"]) and type(row["label"]) is str
                and row["label"] in labels
                and type(row["output"]) is str and 0 < len(row["output"]) <= 512
                and row["output"].isascii() and row["output"].isprintable() and row["output"].strip(),
                "invalid release evidence row")
        key = (row["scope"], row["label"])
        require(key not in found, "duplicate release evidence")
        found[key] = row["output"]
    return found


def project(expected, labels, observations, pin):
    """Normalize order only. Keep the scope on each individual observation."""
    require(set(observations) == {"format", "plan", "rows"} and observations["format"] == OBSERVATIONS
            and observations["plan"] == pin and type(observations["rows"]) is list
            and len(observations["rows"]) <= len(labels) * MAX_SCOPES, "wrong or oversized observations")
    seen = []
    for row in observations["rows"]:
        require(type(row) is dict and set(row) == {"scope", "label", "input", "procedure", "observation"}
                and all(trust.identity(row[k]) for k in ("scope", "input", "procedure"))
                and type(row["label"]) is str and row["label"] in labels, "invalid observation binding")
        value = row["observation"]
        require(type(value) is str and 0 < len(value) <= 512 and value.isascii() and value.isprintable()
                and value.strip(), "empty or invalid observation")
        seen.append(dict(scope=row["scope"], label=row["label"], input=row["input"], procedure=row["procedure"],
                         result=trust.digest(value.encode("ascii"))))
    scopes = sorted(expected)
    rows = [dict(scope=s, label=k, **expected[s][k]) for s in scopes for k in labels]
    return dict(scopes=scopes, labels=labels, expected=rows, observed=sorted(seen, key=key))


def key(row):
    return row["scope"], row["label"]


def compare(trial):
    """Compare every field at each key. Duplicates never select a winning observation."""
    scopes, labels = trial["scopes"], trial["labels"]
    require(scopes and labels and scopes == sorted(set(scopes)) and labels == sorted(set(labels))
            and list(map(key, trial["expected"])) == [(s, k) for s in scopes for k in labels],
            "incomplete release expectations")
    expected = {key(r): r for r in trial["expected"]}
    actual = {}
    for row in trial["observed"]:
        actual.setdefault(key(row), []).append(row)
    gaps = []
    for scope, label in sorted(expected.keys() | actual.keys()):
        wanted = expected.get((scope, label))
        rows = actual.get((scope, label), [])
        if not rows:
            reason = "missing"
        elif not wanted:
            reason = "unexpected"
        elif len(rows) > 1:
            reason = "duplicate"
        elif rows[0] != wanted:
            reason = "mismatch"
        else:
            continue
        gap = dict(scope=scope, label=label, reason=reason)
        if reason == "mismatch":
            gap["changed"] = sorted(k for k in wanted if wanted[k] != rows[0][k])
        gaps.append(gap)
    return gaps


def bind_outputs(expected, labels, data, retained, pin):
    """Check exact outputs before any coverage decision, including for duplicate observations."""
    trial = project(expected, labels, data, pin)
    outputs = evidence_rows(retained, pin, labels)
    for row in data["rows"]:
        require(outputs.get(key(row)) == row["observation"], "unbound release observation")
    require(set(outputs) == {key(row) for row in data["rows"]}, "unexpected release evidence")
    return trial


def inspect(plan_path, observations_path, evidence_path, *, expect_plan):
    """Use only the consumer's independently retained pin and the current inventory."""
    plan = trust.read_record(plan_path, evidence.MAX_RECORD, "release plan")
    require(trust.identity(expect_plan) and trust.digest(canonical(plan)) == expect_plan, "wrong plan pin")
    current, labels = inventory()
    expected = requirements(plan, current, labels)
    data = trust.read_record(observations_path, evidence.MAX_RECORD, "release observations")
    evidence_data = trust.read_record(evidence_path, evidence.MAX_RECORD, "release evidence")
    trial = bind_outputs(expected, labels, data, evidence_data, expect_plan)
    gaps = compare(trial)
    return dict(format=REPORT, diagnostic_only=True, qualification="INCONCLUSIVE", inventory=current,
                plan=expect_plan, observations=trust.digest(canonical(data)), scopes=trial["scopes"],
                required=len(trial["expected"]), supplied=len(trial["observed"]),
                evidence=trust.digest(canonical(evidence_data)), gaps=gaps)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="S4.2 uses Q01–Q21 and validation gates V1–V7. Keep the original "
                                            "name in each v1 gate field. The report cannot qualify a release.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("observations", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--expect-plan", required=True, action="append")
    args = parser.parse_args(argv)
    try:
        require(len(args.expect_plan) == 1, "one consumer pin required")
        report = inspect(args.plan, args.observations, args.evidence, expect_plan=args.expect_plan[0])
    except (OSError, ValueError):
        parser.exit(2, "Invalid release plan, inventory, observations or evidence. No report issued.\n")
    sys.stdout.buffer.write(canonical(report))
    return 5  # Even complete coverage leaves qualification open.


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
