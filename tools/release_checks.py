"""S4 build-only comparisons against the general Lean coverage model."""

import json

from examples.release_coverage import example, synthetic_outputs
from tools import evidence, native, release_coverage as coverage
from tools.repository import require, unique_object


def cases():
    plan, data = example()
    current, labels = coverage.inventory()
    controls = coverage.requirements(plan, current, labels)
    rows = data["rows"]

    def trial(items):
        observations = dict(data, rows=items)
        return coverage.bind_outputs(controls, labels, observations, synthetic_outputs(observations), data["plan"])

    yield "full", trial(rows[::-1]), True
    yield "empty", trial([]), False
    yield "duplicate", trial(rows + rows[:1]), False
    yield "complementary", trial(rows[:len(labels):2] + rows[len(labels) + 1::2]), False
    for i, row in enumerate(rows):
        yield f"omit-{i}", trial(rows[:i] + rows[i + 1:]), False
    for field in ("input", "procedure", "scope", "observation"):
        value = "other" if field == "observation" else "0" * 64
        yield field, trial(rows[:-1] + [dict(rows[-1], **{field: value})]), False


def compare(corpus, output):
    lines = output.splitlines()
    require(output.endswith(b"\n") and len(lines) == len(corpus), "partial S4 output")
    for i, ((name, trial, wanted), line) in enumerate(zip(corpus, lines, strict=True)):
        complete = not coverage.compare(trial)
        require(complete is wanted, f"incorrect Python coverage for {name}")
        answer = json.loads(line, object_pairs_hook=unique_object)
        require(evidence.canonical(answer) == evidence.canonical(dict(caseId=i, complete=complete)),
                f"S4 differential disagreement for {name}")


def exercise(compiler, root, work):
    """Reuse the staged Admission module. Only synthetic cases reach this build process."""
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    build("ReleaseCoverage")
    corpus = list(cases())
    data = evidence.canonical([trial for _, trial, _ in corpus])
    require(len(data) <= 4 * evidence.MAX_RECORD, "oversized S4 corpus")
    (work / "coverage.json").write_bytes(data)
    output = execute(stage("ReleaseCoverageTests"), cwd=work, limit=65536)
    compare(corpus, output)
    print(f"S4 matched {len(corpus)} release coverage comparisons. Qualification remains open.", flush=True)
