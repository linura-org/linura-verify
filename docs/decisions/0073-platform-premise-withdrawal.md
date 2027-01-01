# 0073 · Withdraw a G1 launch premise while preserving offline replay

> **Current cross-reference.** [S4.2](0104-release-gate-snapshot.md) uses this G1 withdrawal control in release evidence comparisons. [G4](../../ROADMAP.md#identifier-inventory) covers the separate question of authentic platform observations.

## Decision

Use the [G1 workgroup model](0054-workgroup.md) to separate replay of a historical computation from a new simulation under current conditions. A new simulation requires a current observation that at least the declared number of per-group scratch slots is available. The only modeled action is `simulate`. No release, GPU or external dispatch operation exists here.

The [driver](../../tools/platform_checks.py) selects two exact configurations for the input `[10, 11, 12, 13]`, pad 41 and six output slots. For each configuration it binds the launch, complete event order, action, checker sources, Lean pins, CPU simulation target and [release inventory](0028-release-coverage.md). Each configuration retains all 21 cases and seven gates as pending and remains `INCONCLUSIVE`. This internal support matrix supplies neither a release plan nor independent observations for any gate.

| Width and declared slots | Output at check with three available | Simulation at use with two available |
| --- | --- | --- |
| 2 | 11, 10, 13, 12 and two unwritten slots | Same output |
| 3 | 11, 12, 10, 41 and two unwritten slots | Withheld |

## What survives withdrawal

[LaunchUse](../../lean/LaunchUse.lean) defines a guard for arbitrary G1 launches, schedules and payloads with decidable equality. It checks the entire approved request against the current request, including the scope, input, launch and action. Both consumer observations must refer to that scope and the same positive epoch. The clock and issue time cannot move backwards. Validity includes the issue time and excludes expiry. Available slots must cover the declared allocation at each point.

- `exactUse` characterizes a returned state by the guard and successful execution of the current G1 request. `checkedFirst` proves that this state was also justified under the initial check. No earlier result is an input to simulation.
- `withdrawal` and `absent` prove that insufficient or unknown slots withhold every result. `safeUse` places both local and neighbour accesses within the current slot count.
- `output` transports the existing G1 output theorem, including spare capacity. Historical execution still depends only on the original launch and schedule.

Use assumes a consumer-selected request, trusted scope binding, clock, active epoch and an authoritative observation for one atomic transition. The model cannot detect a stale value presented as current by the observer or guarantee availability across a real execution interval. Any future dispatch needs independent platform evidence and protection through use.

## Offline checks

Run `make check` with the pinned tools. Each phase rebuilds the two reviewed Lean modules in a fresh directory. The [isolated worker](../../lean/LaunchReplay.lean) checks the transitive axiom inventory with the existing `propext` allowance, reads the generated input and writes only the answer file. It has no socket access or measurement client. A separate Python calculation uses G1's schedule checker and tile rotation. Compare every output slot and every withheld result.

1. `s4.g1_check` replays the original two computations without environmental observations.
2. `s4.g1_use` compares initial and current results for 40 trials. In addition to withdrawing slots, change the input, valid schedule, action, scope, epoch and validity window. Even a schedule with identical output needs a new check. The controls include revalidation at a new epoch, absence at check or use, and an incomplete schedule. Require exactly 33 withheld current results.
3. `s4.g1_cold` repeats historical replay with reversed order and no supplied observations, cached answers or previous worker output. The subsequent M0 and R0 consumers run in a separate checkout with G1 and measurement tools absent. Require cold source replay, direct and stored results and policy-bound evaluation in order after the withdrawal trial.

[Design tests](../../tests/test_platform_checks.py) cover per-scope pending gates, the affected and unaffected computations, temporal checks and missing measurements. Q13 and Q20 remain open for release. Fresh local directories and isolated workers do not establish independent clean accounts, different hosts, a physical platform or a real monitor. The updated build and isolation drivers change checker identity. Follow the [local migration procedure](0010-local-trust.md#migration-and-evaluation) before policy-bound evaluation.
