# 0028 · Compare release observations with a consumer plan

> **Current cross-reference.** [S4.2](../../ROADMAP.md#s4--release-qualification) reviews cases Q01–Q21 and gates V1–V7 for each scope frozen in S4.1. S4.4 governs release authorization.

A reviewer preparing [S4](../../ROADMAP.md#s4--release-qualification) needs to spot missing observations, including a gate that appears only under a different target. Counting labels across a release hides that gap. The [coverage tool](../../tools/release_coverage.py) compares a separate, consumer-pinned plan with a set of observations. It runs offline and executes no recorded procedures.

## Try two synthetic scopes

Use a new private directory. The [example](../../examples/release_coverage.py) generates an artificial plan and artificial observations together to illustrate the format. Its output has no evidentiary value.

```sh
pin=$(python3 -I -B examples/release_coverage.py ./release-example)
python3 -I -B tools/release_coverage.py ./release-example/plan.json ./release-example/observations.json ./release-example/evidence.json --expect-plan "$pin"
```

Expect 56 required rows, 56 supplied rows, an empty `gaps` array and exit **5**. To see the effect of losing the first observation and its evidence, run the following command and repeat the comparison with the same pin.

```sh
python3 -I -B - <<'PY'
import json
from pathlib import Path
for name in ("observations", "evidence"):
    path = Path("release-example") / (name + ".json")
    data = json.loads(path.read_bytes())
    data["rows"].pop(0)
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n", encoding="ascii")
PY
```

The report now identifies one missing scope and label, even though the other scope still has that label. Each well-formed comparison returns `qualification: INCONCLUSIVE` with exit 5. Invalid input, a stale plan or a changed inventory yields exit 2 without a report. Discard partial output on interruption. The [library](../../tools/release_coverage.py) exposes the same report through `inspect(plan_path, observations_path, evidence_path, expect_plan=pin)`.

For the Q01 case, use the [R0 comparison](0043-reproduction.md) alongside independent host records. An empty comparison alone cannot close this case.

## Freeze independent inputs

Use [canonical JSON](../evidence-format.md) via `tools.evidence.canonical` and regular files up to one MiB each. Preserve the plan separately from the evidence and supply its lowercase SHA-256 digest from a protected consumer record. Never take that pin from the submitted observations. Use a stable, reviewed checkout.

1. Create a `linura-verify.release-plan/v1` object with `format`, `inventory` and `scopes`. The library's `inventory()` returns the digest and labels after checking the [matrix](../qualification.md), all case assignments and the release gates. The digest covers the UTF-8 matrix text read with normalized line endings and the owner mapping in one canonical record. Editing the matrix requires a new plan.
2. Select 1–16 distinct scopes. Each has a `context` and `controls`. Specify the exact commit as `revision` (40 or 64 lowercase hex characters), a `profile` and a `target`. Pin `artifact`, `checker`, `toolchain`, `configuration`, `environment`, `policy` and the replay `plan` by SHA-256. Use `scope_id(context)` to hash the entire canonical context. Changing any of these fields changes the scope.
3. For each scope, include one control for every Q01–Q21 case and each of the seven gate names. Each control pins `input`, `procedure` and `result` by SHA-256. Decide the deterministic observation format before running each procedure. Hash the exact printable ASCII result without a newline. A negative case can require an observed rejection. Keep the inputs, procedure, raw records and their derivation available for independent review. This version supports no exemptions.
4. Collect a `linura-verify.release-evidence/v1` object with `format`, `plan` and one retained procedure output per scope and label. Then collect a `linura-verify.release-observations/v1` object with `format`, `plan` (the release plan digest) and `rows`. Each row includes the `scope` digest, `label`, `input` and `procedure` digests and an `observation` of 1–512 printable ASCII characters with some non-space content. At most 448 rows can be submitted. Preserve duplicates for diagnosis. Each evidence row contains `scope`, `label` and the exact printable ASCII `output` retained from the procedure. Every observation must equal its evidence output for the same scope and label. The report binds all three input files by digest and identifies missing, duplicate, unexpected, mismatched or unbound rows without echoing observations.

## Proof and limits

The [Lean model](../../lean/ReleaseCoverage.lean) aligns ordered rows with the product of nonempty, duplicate-free scope and label lists. `exactCoverage` proves both directions of exact agreement with every expected row. `sameScope` and `withheld` prove that a covered pair has a matching observation in its own scope and omitting that pair prevents completion. The native `s4.coverage` phase [audits dependencies](../../lean/ReleaseCoverageTests.lean) under the existing `propext` allowance and [compares](../../tools/release_checks.py) the Lean implementation with Python, including complementary scopes, duplicate observations, changed bindings and every single omission in the example.

These theorems concern typed rows. They assume the selected scope, reviewed expectations and projection of typed observations after the separate Python check of retained evidence. The Python decoder, ordering, inventory construction, digest computation, Lean toolchain and host remain trusted for the experiment. The CLI runs Python only. It cannot authenticate who ran the procedure, establish freshness or prove the retained output occurred. A fabricated pair can still match, but an observation cannot silently diverge from its separately retained evidence record. Independently validate the artifacts and replay the proofs. The existing `qualify` command still requires fresh replay and lists all pending gates. Coverage grants no approval or policy authority.


## Retained output migration

The original coverage comparison only took observations and the plan. The typed projection and Lean comparison retain that historical meaning. Current CLI and snapshot checks also require a canonical evidence file. Supply one output per distinct observed key, up to 448. Omission, unrelated evidence, duplicate evidence or contradictory observations invalidate the input. Matching duplicates still produce coverage gaps. Never derive retained evidence from observation rows in real use. The example uses synthetic copies solely to test wiring.
