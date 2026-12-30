# 0013 · Measure offline replay

[Track I](../../ROADMAP.md#performance-and-tool-comparisons) starts with the existing two-function R0 consumer. The [measurement harness](../../tools/benchmark.py) observes the same native suite in `make check` and `make benchmark`. It adds no verification pass to CI. A timing sample cannot satisfy an obligation, skip replay, authorize an action or qualify a release.

## Reproduce a run

Use a clean, reviewed revision on Linux x86-64. [Provision the pinned compilers](../../CONTRIBUTING.md#local-checks) once and disconnect. Run from the repository root. Allow several minutes for each repetition.

```sh
git rev-parse HEAD
make benchmark
python3 -I -B tools/repository.py benchmark --runs 3
```

The last command runs three complete native suites. Choose 1–100 runs before starting. Python tests and repository checks run once outside the measured suite. Each repetition uses a fresh process and temporary build directories, the cached Lean archive and installed Rust toolchain. No network access is required. A fresh workspace does not imply cold operating system caches. The workload is deterministic and has no random seed.

To compare fresh runs with explicit latency, CPU or memory limits, follow the [replay budget guide](0025-replay-budgets.md). Choose the limits before measuring. A budget comparison cannot qualify a release.

Retain the revision, exit status and all `I1 sample` and `I1 summary` lines. Each prefix is followed by JSON. A sample records the run number, workload digest, tool versions, Lean archive digest, platform, CPU affinity count, host page counts and individual operations. The digest covers the driver, proof producers and consumers, J1 corpus, Rust workspace, A1 extensions, pins, contracts, examples and qualification inputs. A changed fingerprint during a run invalidates the sample. Keep the checkout stable. Endpoint comparisons cannot detect a transient edit restored before the second read.

## Reading the measurements

| Phase | Work included |
| --- | --- |
| `suite` | The whole native check including archive verification, setup, all fixtures, rejection tests, isolated workers, cold replay and cleanup. |
| `j1.admission` | Compilation, axiom audit and differential checks for the [typed admission model](0011-admission-model.md). |
| `j12.projections` | Within `j1.admission`, compare both entries and all six [R0 projections](0031-statement-construction.md) with the Python planner, including formula and withholding controls. |
| `m0.produce_tests`, `m0.replay_tests` | Producer and consumer builds with their existing development tests. Each includes its temporary directory lifetime. |
| `m0.cold`, `r0.cold` | Standalone commands in a checkout without producer modules. R0 includes planning, M0 checking, both source proofs and report validation. |
| `r0.plan`, `r0.direct_store`, `r0.stored` | CLI planning, direct packet replay with publication and fresh replay from the store after deleting the original packet. The manifest and proof sizes are logical bytes. |
| `r0.migrate`, `r0.evaluate`, `r0.deny.*` | Policy-bound migration, successful evaluation and each [trust recovery control](0010-local-trust.md). The plan and packet identify the initial approved request for these mutations. |
| `a1.produce`, `a1.replay` | The [extended inventory](0012-entry-inventory.md). Production includes building the producer. Replay is the positive attempt with prepared modules, after the rejection controls. |
| `q14.<change>` | One [differential trial](../../tools/q14.py) from dependency selection through comparison, with graph size and actual kernel calls. Includes interruption, denial and false-result controls. |
| `q14.<change>.selective`, `q14.<change>.full` | Paired callbacks on successful cases. Each rebuilds the observations. Only the selective path can reuse checked facts. Selection and comparison belong to the enclosing trial. |
| `i2.<case>`, `i2.<case>.selective`, `i2.<case>.full` | [Dependency scaling](0014-dependency-scaling.md) with synthetic inputs. Invalid graphs have only an enclosing rejection phase. |
| `d1.controls`, `d1.replay` | [F3 resource checks](0027-f3-resources.md). Time the rejection controls and positive replay separately. The proved bounds describe the linked program, while these phases measure the checker. |

Wall time uses a monotonic clock. CPU time combines the driver with completed children and their waited-for descendants. Both are in nanoseconds. `max_process_rss_kib` reports the largest Linux resident high-water mark among the driver and its waited-for children for that repetition. It cannot measure concurrent aggregate memory or per-phase peaks. The host CPU and page counts do not establish container entitlements. Nested times overlap. Do not add them or subtract unrelated phases to estimate a component cost.

The [scope checks](0042-measurement-scope.md) run even on a single sample. The summary groups like phases across successful runs of the same workload, environment and observed work. Median uses the middle observation or the mean of the two middle observations. The nearest-rank p95 field stays null below 20 observations. Twenty observations allow reporting this statistic but do not establish a stable tail estimate.

## Failure and trust boundaries

A completed control means the expected rejection was observed. Unexpected exceptions, interruptions and timeouts propagate. The worker emits partial measurements when it can. A killed worker can leave no record. A failed worker, missing phase, incomplete report or changed workload stops the series without a summary. Treat any nonzero exit as an incomplete series. The parent reads a separate temporary descriptor and never derives outcomes from human-readable logs.

Timing data stays outside the public consumer inputs and semantic decisions. Changes to the shared driver still change checker identity. Review plans and [migrate earlier evidence](0010-local-trust.md#migration-and-evaluation) before policy-bound use. Single runs on hosted workers establish a reproducible procedure. Minimum, typical and stressed machines, controlled cache conditions, larger real proof graphs, independent comparisons and [release budgets](../qualification.md#4-reliability-and-performance) remain open.
