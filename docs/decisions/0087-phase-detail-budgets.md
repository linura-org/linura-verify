# 0087 · Pin the observed work in a replay budget

The [I1 harness](0013-replay-measurements.md) checks the workload, validates each sample and requires repetitions to describe the same work. The [joint budget](0061-joint-budget.md) compares costs on that series. Two series can each be internally consistent yet use different proof packets. A configured cache can also miss. To compare the cost of a specific operation, the reviewer needs to select the expected work before the first measurement.

## Freeze the policy

Use the [budget driver](../../tools/budget.py) with `linura-verify.budget/v3`. Keep the v2 environment, repetition count, joint allowance and numerical ceilings. Add an `expected_details` object keyed by phase name.

- Include `suite` and every phase with a timing ceiling. Include other phases to require their observations as controls, even without timing them against a limit.
- For each selected phase, supply its complete I1 `details` object. An empty object requires exactly zero fields. Object key order is immaterial. List order, scalar types and every nested field matter. Additional fields within a pinned object invalidate the comparison.
- Review a separate prototype run and the intended plan, packet and tool identities. Keep the approved policy outside the checkout. Never derive the expected values from the series being scored.

This example shows the shape of a policy for one R0 replay. Replace the environment, identifiers, packet size, suite details and ceiling with reviewed values. The empty environment cannot match a live run.

```json
{
  "format": "linura-verify.budget/v3",
  "environment": {},
  "runs": 1,
  "max_misses": 0,
  "phases": {"r0.cold": {"wall_ns": {"per_run": 30000000000}}},
  "expected_details": {
    "suite": {},
    "r0.cold": {
      "plan": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "packet": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      "proof_bytes": 52084
    }
  }
}
```

If a harness records `{"diagnostic_build":"compiled"}` in the suite details, pin that entire object to require compilation. A run reporting `"restored"` or omitting the field then fails the comparison even if the environment and timings agree. Separate policies can cover different observed modes. These pins check what the harness reports. They cannot establish a cold operating-system cache.

## Compare fresh runs

```sh
python3 -I -B tools/budget.py "$HOME/replay-budget.json"
```

The [series driver](../../tools/benchmark.py) checks the selected observations in each validated sample before launching another worker or printing a summary. An absent phase or mismatched detail stops the comparison with exit 2. Raw samples remain available for diagnosis. No summary or budget result is issued. A joint allowance cannot excuse a change in work.

Completed v3 reports include the matched `observed_details` from the first sample and the digest of the policy file. Exit 0 means the limits held. Exit 1 means a ceiling or the joint allowance was exceeded. The existing 64 KiB, five-level nesting, 1024-byte string and integer-only numeric limits apply to the entire policy. A p95 limit still requires at least twenty runs. V1 and v2 retain their original formats and reject the new field.

> **Current cross-reference.** In the preceding sentence, “V1” denotes [budget format `linura-verify.budget/v1`](0025-replay-budgets.md). The [V1 soundness regression gate](../qualification.md#4-reliability-and-performance) is a separate release requirement.

The [regressions](../../tests/test_budget_scope.py) cover identical timings under different observations, stale plans, omitted controls, typed substitutions and late failures. Trust the same local harness and stable checkout as I1. These diagnostics cannot authenticate a host, replace independent replay, admit a proof or qualify a release.
