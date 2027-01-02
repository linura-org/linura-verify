# 0101 · Schedule fresh consumers after the producer exits

> **Current cross-reference.** I14 measures the cost of fresh consumers. [I11 artifact reuse](0088-compiled-restored-equivalence.md) cannot replace an independent cold replay.

> **Later extension.** [ADR 0168](0168-cold-selection.md) adds an independent J12 job to the original eight. The historical timings below predate that job.

## Motivation

In a local four-CPU run at `4bc93a1`, the cold part of group 8 took
348.091 seconds. I4 took 23.437 seconds and I5 took 76.566. Stored replay,
migration and evaluation together took 79.541 seconds. Even rejecting the
stale plan spent 15.858 seconds starting a compiler that could never
check it. This single observation sets scheduling priorities. It does
not estimate hosted throughput.

## Decision

Keep the [group 8](../offline-schedule.md) join after integration and
release all build outputs. Q14 already uses a second process for its
independent traversal. Do not nest the new pool around that comparison.
The [cold coordinator](../../tools/cold.py) stages only the reviewed
source consumer and proof packet. Run standalone planning without a
packet, the CLI plan and the explicit direct replay. Bind the plan
digest and exact manifest, then remove the supplied file.

The existing [scheduler](../../tools/suite.py) dispatches eight jobs
with private compiler extraction and process accounting.

| Job | Work that must complete |
| --- | --- |
| Model | M0 CLI in its smaller checkout without source tooling |
| Source | R0 CLI with exactly the standalone plan transcript |
| Recovery | Original store, fresh replay, portable comparison, reproduction, migration, evaluation and every denial |
| Matrix | I4 implication, reverse direction and negative controls |
| History | I5 source and image replay with independent revision pins and stale image rejection |
| Qualification | CLI and library agreement, then fresh replay and exact inconclusive report |
| Invalidation | Reject stale evidence, recheck both changed graphs and retain one proof |
| Refutation | Change a required result and reject it at the clause check without a decision |

Only recovery operates on the original evidence directory. Qualification
and invalidation materialize independent copies of the checked manifest
and packet as untrusted candidates. They cannot see policy changes made
by recovery. The recovery worker checks the unchanged history before it
returns. No compiler outputs, active trust or release decisions cross
between jobs. A failure anywhere fails the suite.

## Compiler and resource boundary

A stale expected plan now fails before Lean startup. After matching a
plan, the driver authenticates the complete archive, extracts the compiler,
checks its version and rechecks the input snapshot. For the reviewed
Linux release it selects the interpreter, shared libraries, complete
module environments and IR with signatures. Omitting IR breaks the
JSON derivations in ProofData. No compiler, packet check or replay result
is cached. Other releases use full extraction and one cold worker.
Updated driver identities require normal policy migration. The I4 driver
participates in the historical model identity, so regenerate both sample
pairs with [the history example](../../examples/history.py), including
the increment case, and review the exact pins.

When available a Linux anonymous file holds the verified compressed bytes.
Seal against writes, expansion and truncation before passing it to tar.
Release that descriptor before Lean starts. A seal or extraction failure
is fatal. Otherwise use the original private disk staging path. Both paths
verify the actual input bytes before extraction.

Use the CPU, cgroup and memory limits from the offline scheduler, with a
2,816 MiB disk estimate per simultaneous extraction and 256 MiB reserve.
The compressed input uses about 631 MiB of memory during extraction.
Pressure prevents additional dispatch. Insufficient capacity allows one
attempt, never omission. These estimates cannot prevent resource exhaustion.

On Linux with pressure stall information, defer another extraction if
the ten-second I/O `some` average reaches 35%. This scheduling hint is
above the observed single-worker peak on the local four-CPU host.
Concurrent extraction reached 43% during the paired trial. Reassess
the threshold on other storage. A missing PSI file retains the other
limits. A malformed reading permits only one active worker. The scheduler
checks again after a job finishes and records I/O deferrals in
`io_backoffs`. No pressure reading can drop a check or grant a result.

## Reproduce and inspect

After provisioning, run the following from the reviewed checkout.

    LINURA_VERIFY_JOBS=3 python3 -I -B tools/cold.py --compare

The experiment requires two available slots and a reviewed diagnostic
profile. It starts with an empty private cache, measures fresh diagnostic
compilation, then measures verified restoration separately. Each repetition
generates its own packet and discards the producer before measuring cold
replay. Consumer timings exclude diagnostic preparation. The
[artifact comparator](../compiled-restored-equivalence.md) checks the
actual packet and ordered workload projections across both repetitions.
Validate portable and reproduction identities against the original
replay and require the complete I4 and I5 workloads in each repetition.
No comparison succeeds without overlapping execution intervals recorded
by the workers themselves. Queued work alone is insufficient. Filesystem caches are
uncontrolled. Use repeated paired measurements on the same host and
report workload, slot count, CPU, pressure and timing alongside each other.

The [tests](../../tests/test_cold.py) include process loss, pressure,
interruption, stale plans, mixed scope and sealed-stream controls.
Neither a speedup nor agreement here is independent release qualification.
