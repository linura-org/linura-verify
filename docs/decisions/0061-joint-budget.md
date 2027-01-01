# 0061 · Count replay runs that miss any selected ceiling

> **Current cross-reference.** [D7](../../ROADMAP.md#identifier-inventory) tracks execution budgets and physical limits. An I1 sample that meets these ceilings supplies observations for the measured host only.

The [I1 budget](0025-replay-budgets.md) evaluates each distribution independently. Consider twenty runs with two phases. If the slowest sample of both phases occurs on run 20, both can have acceptable p95 and only one run misses either ceiling. Move one spike to run 1 without changing its size. Both distributions stay identical, yet two runs now miss. A consumer that cares about the entire run needs to preserve this pairing.

## Freeze the policy

Use the [same setup, workload and host pins](0025-replay-budgets.md#freeze-the-comparison). Select `linura-verify.budget/v2` and set `max_misses` to an integer from zero through one less than the number of runs. Replace the illustrative environment and numbers with independently chosen limits before starting the series.

```json
{
  "format": "linura-verify.budget/v2",
  "environment": {},
  "runs": 20,
  "max_misses": 1,
  "phases": {
    "r0.cold": {"wall_ns": {"p95": 10000000000, "per_run": 12000000000}},
    "r0.stored": {"cpu_ns": {"per_run": 5000000000}}
  }
}
```

Run `python3 -I -B tools/budget.py "$HOME/replay-budget.json"`. At least one metric must set a per-run ceiling. Its range and units match v1. For a strict maximum set the allowance to zero. A v1 policy cannot include either new field.

## Decision and replay

1. Run the entire fresh series with the existing [scope checks](0042-measurement-scope.md). An incomplete run, worker failure or optional phase missing from the requested set stops comparison. A missed ceiling allowance cannot excuse incomplete measurements.
2. Within each phase and metric list the one-based runs strictly above its per-run ceiling and report the maximum. Count the union of those indices. Multiple simultaneous misses cost one allowance. Equality always fits.
3. Independently enforce every requested median, p95 and peak RSS limit. The union cannot excuse a violation of any of these limits. Preserve the existing exit codes and file digest. In both versions compare the sum of the two middle observations against twice the median limit. With an odd number of observations the middle value counts twice. The exact integer `twice_observed` governs even when the displayed half-unit median rounds.

The [tests](../../tests/test_benchmark.py) move spikes across runs, cross the 53-bit float precision boundary, exercise missing work and check invalid policies before launching workers. The [driver](../../tools/budget.py) consumes the samples directly from the validated series. No saved summary supplies measurements. The ceiling is a diagnostic on a finite sample. It cannot impose runtime quotas, establish a worst-case bound or pass a release gate.

Use a [v3 budget](0087-phase-detail-budgets.md) when every run must match independently selected phase details, including the first run.
