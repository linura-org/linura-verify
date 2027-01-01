# 0025 · Compare fresh replay measurements with a budget

> **Current cross-reference.** These I1 ceilings apply to measured replay costs. [D1](0027-f3-resources.md) separately bounds work in the F3 execution model.

Use [the budget command](../../tools/budget.py) for the [performance comparison](../../ROADMAP.md#performance-and-tool-comparisons) on one reviewed checkout and host. It runs the native [I1 series](0013-replay-measurements.md) directly. Reading a saved summary would lose worker exit status, individual peaks and evidence that each repetition covered the baseline.

The [scope checks](0042-measurement-scope.md) must pass before any measured cost is compared with its ceiling.

## Freeze the comparison

Run `make design` separately. Provision the [pinned tools](../../CONTRIBUTING.md#local-checks) on Linux and record a prototype run with `make benchmark`. Copy the complete `environment` object from its summary into a local JSON file outside the checkout. Choose the repetitions, phases, units and integer ceilings before the measured run. This example shows the shape only. Replace the empty environment and illustrative numbers with your reviewed inputs.

```json
{
  "format": "linura-verify.budget/v1",
  "environment": {},
  "runs": 20,
  "phases": {
    "r0.cold": {"wall_ns": {"p95": 10000000000}},
    "r0.stored": {"cpu_ns": {"median": 5000000000}}
  },
  "max_process_rss_kib": 1000000
}
```

Select at least one named phase. For each phase select one or both of `wall_ns` and `cpu_ns` and at least one of `median` and `p95`. Use 1–100 runs and at least 20 for p95. The optional memory limit covers the largest single-process high-water mark across all runs. I1 cannot measure per-phase or concurrent aggregate memory. Limits are inclusive integers from 0 through 2⁶³−1. Use a regular UTF-8 file of at most 64 KiB.

```sh
python3 -I -B tools/budget.py "$HOME/replay-budget.json"
```

The current workload and host fields must match before the first run and in every sample. Missing requested phases, missing baseline work, changed details or failed workers stop the series. Retain the file, revision, I1 output and exit status. The final `I1 budget` line binds the exact input file by SHA-256 and reports each observed value and ceiling. Exit 0 means every requested ceiling held. Exit 1 with a complete report means at least one was exceeded. Exit 2 signals invalid input or an incomplete check. Discard partial output on interruption or any missing report.

Measurements describe only the selected costs on this workload. Host fields cannot establish identical machine load. The tool enforces no runtime quotas and supplies no release limits, proof evidence or [qualification](../qualification.md#4-reliability-and-performance). The existing CI and benchmark commands require no budget.

Use the [joint budget](0061-joint-budget.md) to bound the number of runs that miss any per-run ceiling across selected phases. Both versions use exact doubled medians when evaluating an integer ceiling.
