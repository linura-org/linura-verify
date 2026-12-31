# Offline verification schedule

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
| 8 | Independent replay, recovery and integration checks | Join all workers before H1 and Q14. Release the entire build before the cold consumer, R0 and recovery checks. |

## Resource limits and failures

Set `LINURA_VERIFY_JOBS` to 1, 2 or 3. The default is three, capped by CPU
affinity. This limits concurrent jobs, not each compiler's internal threads.
Each native repetition starts fresh. A Linux process pool inherits a private
snapshot from the single-threaded coordinator. Its trusted Python drivers
share the same OS identity. Processes separate mutable state and timing
counters but provide no security boundary against malicious code.

The scheduler starts longer dependency chains first, then uses declaration
order for ties. Concurrent execution changes log order. It collects phase
measurements in declaration order, records the worker count and rejects
failures, missing results, mismatched jobs and incomplete measurements.
The suite's wall time includes shared compilation. Job times overlap. CPU
accounting includes waited-for descendants, and peak RSS describes the
largest individual process. Compare only like workloads and environments.
No release budget or throughput target follows from these timings.

## Incremental compilation within one invocation

The [dependency builder](../tools/lean_reuse.py) compiles four exact reviewed
Lean modules once after archive and version verification. It checks full
source bytes, import prefixes, flags, compiler identity, workspace and object
digests. Eight diagnostic workspaces receive independent copies for fourteen
dependency requests. A changed source disables the optimization. Drift during
use or suspicious files abort the run. There is no persisted object cache.

Only the build harness gains scheduling and reuse logic. The shared driver
changes checker identity, so regenerate plans and evidence. The proof kernel,
allowed assumptions, TCB audits and qualification requirements are unchanged.
No cached proof outcome, build measurement or queue prediction can substitute
for fresh verification. The standalone consumer has no dependency on the
scheduler, diagnostic builder, network or CI.
