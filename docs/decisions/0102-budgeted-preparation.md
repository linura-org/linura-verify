# 0102 · Budget speculative work on a single standard runner

> **Current cross-reference.** I12 schedules advisory work under a bounded runner budget. [I10 measurements](0090-runner-capacity.md) describe observed capacity.

## Scheduling

Keep the first two positions for the combined FIFO build. The separate
[queue scan](../queue-overlap.md) already finds stack, decision, resource
and known semantic conflicts among later positions. Keep its two-wave
ceiling and rotating reservation. On the hosted path, leave at least one
capacity slot available where possible, lower worker priority and fall
back to one worker on pressure. Two waves of one worker preserve the
existing workflow deadline. No additional job, privileged step, credential,
shared cache or required check is introduced.

To order independent jobs after the rotating reservation and downstream
chain priority, restrict cost comparisons to groups of four in FIFO order.
A local calibration at main `71da7afe113efd3905dfeeea6b300d4846015acf`
used the existing 238 Python files with six disjoint fixture commits
adding 1, 1, 1, 2, 8 and 32 small Python files respectively. A timed scan
with two workers spent 2.721, 2.715, 2.997 and 3.213 seconds respectively
on the four later candidates, including Git and worker startup. Use
2,700 ms plus 16 ms per changed Python path as a coarse ordering estimate.
The first and last samples give about 16 ms per file. Deletions can
overestimate the cost. Shared parses, machines and history size can change
this relationship. No estimate determines acceptance or skips a gate.

## What can be reused

Within one worker, identical input and result trees share a bounded file
inventory. Within one scan the trusted coordinator supplies the second
wave with sorted Git blob IDs successfully parsed by the first. Each worker
gets this list on private stdin. No PR, path, prior invocation or environment
variable supplies it. Every worker inventories its own hypothetical squash,
intersects this list with the current Python files and reports distinct
parsed and shared counts. Missing inventory coverage or inconsistent
accounting aborts the scan. The coordinator checks the worker's request
digest against the exact base, candidate, merge base and prior blob list.
It rejects duplicate fields, noninteger counts, incomplete checks and
unknown blockers. A conflict or failed parse contributes no facts.
The pool shares neither Git workspaces nor verdicts. Candidate text is
never imported or executed during the scan.

Every scan records original trees, including deferred positions. Its digest
includes the exact ordered pins, derived dependencies, actual schedule,
runtime and results. The [FIFO predictor](../../tools/predict_integration.py)
and [materializer](../../tools/predict_build.py) also pin trusted prediction
and scheduling code, workflow configuration, compiler pins, Git settings
and local Git and Python binaries. Recheck these after work and reject drift
even when the resulting tree is unchanged. The sandboxed build keeps its
separate before and after checks. It never consumes these syntax facts.

Git integrity and the trusted local runtime remain assumptions. These
digests are descriptive identifiers, never attestations. A changed ref or
remote snapshot invalidates the entire prediction. Missing tools, crashes
and integrity failures still stop the run. Keep the actual integrated
checks, independent review, post-merge verification and offline replay
separate from all speculative work.

## Publishing a scan

The [trusted workflow](../../.github/workflows/queue-overlap.yml) shares
the [FIFO capture](../../tools/forecast_snapshot.sh) and its canonical
validation. Bracket public tracking-ref acquisition with complete
paginated captures and check main around each scan snapshot.
A full last page needs an explicit empty next-page
response. This handles exactly 100 entries without treating a truncated
export as complete. Pin the original rows before work and withhold the
entire local result on valid queue or main drift. Keep API failures,
missing inputs, worker faults and invalid captures visible as failures.
The scan cannot grant approval or satisfy a required check.
