# Offline verification schedule

I10 schedules verification. Group numbers identify execution groups within one run. [Milestones](../ROADMAP.md#identifier-inventory) describe the work those groups check.

`make check` runs every group for the checked-out revision. The same schedule
runs independently for the PR head, proposed merge and resulting main commit.
The [coordinator](../tools/suite.py) prints job names, elapsed seconds and
outcomes. The [benchmark](decisions/0013-replay-measurements.md) remains the
source of structured timing data. Repository checks precede the native sample.

| Group | Responsibility | Execution |
| --- | --- | --- |
| 1 | Repository consistency, documentation and Python tests | Doctor, docs, all tooling tests and design examples must pass first. |
| 2 | Lean foundational proofs | M0 producer and tests, then fresh replay after releasing the producer directory. |
| 3 | Rust compilation, formatting, linting and tests | Check the pinned host and workspace before fanout. Use a private offline Cargo home and target for formatting, Clippy, both test and build profiles and their full corpora. |
| 4 | Source correspondence and extraction | A1 and dependent source checks share a workspace. I6 uses a separate conformance directory. |
| 5 | Compiler lowering and composition | Keep embedded F1–F3 with their original source checks. F4 waits for the A1 chain, then F5 can use the same files. |
| 6 | Admission, policy and trust verification | I4 runs independently. Release coverage waits for J1 in the assurance workspace. |
| 7 | Parser, buffer, concurrency and persistence experiments | Separate jobs for each independent profile, including queue, FIFO, grid, meter and prefix log. |
| 8 | Independent replay, recovery and integration checks | Join all workers before H1 and Q14. Release the entire build before [eight original cold jobs](decisions/0101-cold-consumers.md) and [J12 cold selection](decisions/0168-cold-selection.md). Keep the original-store recovery chain together. |

The [three meter jobs](decisions/0149-meter-isolation.md) read the same
staged arithmetic. Each writes its Rust inputs only in its own compiler
directory, including the negative controls.

## Resource limits and failures

Set `LINURA_VERIFY_JOBS` to 1, 2 or 3 (default 3). The coordinator limits
the native pool to the CPU affinity and the visible CPU and memory ceilings
at the cgroup v2 mount root. It budgets 2 GiB of physical memory per slot
with a 512 MiB reserve, always allowing one job. Under 2 GiB of available
host memory it waits for an active job to finish before adding another.
These estimates cannot enforce compiler thread counts, private child cgroup
limits or the peak of a process tree. Allocation failures still fail the run.

Each native repetition starts fresh. A Linux process pool inherits a private
snapshot from the single-threaded coordinator. Its trusted Python drivers
share the same OS identity. Processes separate mutable state and timing
counters but provide no security boundary against malicious code.

For the 34 jobs in groups 2–7, the coordinator ranks ready jobs by remaining
seconds on their longest prerequisite chain. When two jobs estimated at 30
seconds or more overlap, prefer a shorter companion. After eight bypasses
ready jobs take priority in order of time waiting, then declaration order.
A failed prerequisite never unlocks its successors. The coordinator rejects
missing, duplicate, malformed and failed measurements. The original I1
validators still check each profile’s obligations and the entire joined run.

The checked-in durations use the larger elapsed time rounded up from two
four-CPU trials of projected tree `c64ae573cb9997d6ae95313b072cf768331e4209`.
A1 → F4 → F5 took 420.3 and 429.0 seconds. The largest individual process
reached 1,627,204 KiB across both runs. These are scheduling hints, with no
effect on acceptance. To recalibrate, compare completed group logs for the
same workload and configuration. Preserve the job inventory, check each
duration and review the estimates alongside the corresponding I1 samples.

Concurrent execution changes log order. Phase records remain in declaration
order. Each group log includes elapsed and CPU seconds (including waited-for
children) and the worker’s lifetime peak individual RSS in KiB. The
`Diagnostic schedule` line reports dispatch-to-collection durations, longest
dependency path, elapsed and summed occupied slot time in nanoseconds, and
memory backoffs. Divide occupied time by elapsed time times slots to estimate
pool occupancy. It excludes shared setup and groups 1 and 8. The I1 suite
wall clock includes shared compilation and group 8. Neither metric estimates
end-to-end PR throughput or establishes a release budget.

The separate `Cold schedule` line reports dispatch timing after direct
store preparation, including pressure backoffs. Its `overlap_ns` value
counts each nanosecond with two or more active cold workers once, using
monotonic intervals recorded inside each process. Time waiting for a worker
or collecting its result contributes only to dispatch timing. The enclosing group 8
cold duration includes that preparation and cleanup. Do not sum nested
job durations into the enclosing wall time. The `Diagnostic preparation`
line measures verified object compilation, restoration or the fallback
to individual builds. It supplies no warm verdict to a cold consumer.

## Verified incremental compilation

The [dependency builder](../tools/lean_reuse.py) compiles four exact reviewed
Lean modules at most once after archive and version verification. It checks full
source bytes, import prefixes, flags, compiler identity, workspace and object
digests. Sixteen diagnostic workspaces receive independent copies for 27
dependency requests. The helper lifetime profile only shares SliceBounds.
Its later FifoHistory compilation follows a separate unpinned import and
must still run. Producer and replay workspaces always have fresh builds. A changed source disables the optimization. Drift during
use or suspicious files abort the run. The optional
[cache validator](../tools/incremental_build.py) accepts one fixed binary
bundle, `diagnostic-v2.bin`. Its first 32 bytes are a SHA-256 digest of the
build context. The validator derives that context independently from the host
target, reviewed archive and compiler pins, flags, normalized private compiler
environment, source and ordered object pins, M0 policy, source checker and
cache drivers. Both CI lookup keys hash the corresponding checkout inputs.
The digest only detects drift. Before any import the validator also checks
the actual compiler, complete diagnostic source closure and all four object
lengths and hashes against the reviewed pins. Review all pins as a unit. The reference objects were compiled
three times with the pinned Linux x86-64 toolchain in independent runs. A
compiler or source update requires reproducing the object pins before
enabling reuse for its new identity.

Every fresh build of that reviewed profile must exercise a private bundle
round trip, including when no runner cache is configured. Before staging
anything for the runner, save the four compiler outputs to a new scratch
directory and load them through the production validator. Check equality of
the complete bytes. Require misses for a changed dependency, different flags
and a one-bit change to the scratch bundle. Use the already verified copy
to restore both the buffer and FIFO dependency prefixes into new diagnostic
workspaces. Check their exact inventories and original object modes. Then
[compare the four materialized objects](compiled-restored-equivalence.md)
against the clean compiler outputs and print the inventory digest. The bundle
carries bytes only. Set both disposable comparison trees' files to mode
`0644` after the mode check so the digest is independent of the host umask.

A discrepancy fails the build before workers start. Discard these workspaces
and supply only the fresh compiler outputs to the clean jobs. The round trip
runs inside the existing suite timing and adds no compiler call. A changed
source still takes the individual build path. An unsupported bundle profile
cannot supply or publish cache bytes.

On a hit, materialize both import prefixes again in fresh private workspaces
before starting any worker. Check exact file sets, links and modes against
the process's new-file mode. Normalize the comparison copies as above and
read them back through the same inventory scanner. Compare all four paths,
lengths and hashes against the reviewed pins independently of the loaded
snapshot. A discrepancy here stops the build. This checks warm restoration
without another compilation. These same-host checks establish neither
independent reproduction nor release qualification.

Only the PR head restores candidate bytes. A missing, unsupported or corrupt
bundle takes the fresh path. CI restores only the file in a dedicated private
directory under the runner temporary directory. The directory is never a
Lean search path. The merge and main jobs start with an empty directory.
Only a successful public main push job publishes the freshly compiled bundle.
No PR publishes to the shared cache. Local builds require no cache service.
Each job still runs all tests, proof audits and clean replays, including the
paired full and selective checks. No change-impact heuristic skips a gate.
The sample records whether a cache was configured and whether the four
modules were restored, compiled once or built individually. The benchmark
rejects series that mix those modes.

Only the build harness gains scheduling and reuse logic. The shared driver
changes checker identity, so regenerate plans and evidence. The proof kernel,
allowed assumptions, TCB audits and qualification requirements are unchanged.
No cached proof outcome, build measurement or queue prediction can substitute
for fresh verification. The standalone consumer has no dependency on the
scheduler, diagnostic builder, network or CI.
