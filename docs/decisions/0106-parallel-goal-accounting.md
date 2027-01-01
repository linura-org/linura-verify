# 0106 · Measure concurrent searches against the same frozen goals

## Decision

Compare a single scripted strategy at widths one and two. A run can spend
more time in its worker processes than its wall time. Counting only the wall
time would hide extra work. Keep [serial H5](0077-h5-evaluation-records.md)
unchanged. Add a separate [paired comparison](../../tools/h5.py) that
enforces both the elapsed ceiling and that same ceiling on summed attempt
durations. Sum all submitted bytes, inference tokens and inference costs
including rejected hints. These are elapsed measurements, not CPU counters.

Use the same checker and contract, seed, sorted goals and ceilings for both
widths. Supply a start offset and zero-based worker slot per attempt in
each sample. Require nonempty intervals inside the run, sequential work
per slot and sequential retries per goal even if the slot changes. Count
the union of the intervals once towards active wall time. Report the time
with two active attempts separately. Overhead is the remaining wall time.
Timeouts and errors stay in the denominator. Preserve the final unresolved
reason separately from all rejections. Never infer overlap from slot count.

## Reproduce the calibration

With the [pinned archive](../../CONTRIBUTING.md#local-checks) available,
run `python3 -I -B tools/h5_workers.py --compare` offline on a machine with
two available slots. Save stdout and stderr separately. Run the controls
with `python3 -I -B -m unittest discover -s tests -p 'test_h5*.py'`.
The calibration is opt-in. It adds no work to the mandatory proof replay.

The [driver](../../tools/h5_workers.py) builds one checker snapshot from
the pinned sources. Keep its build time separate from search. The normal
[H2](../../tools/h2.py) checker identity includes its driver, so edits to
the shared proposal and consumer functions invalidate prior observations.
Each goal gets its own checker directory, fresh Lean processes and an
isolated script. One goal checks the original provider. The revised
provider first refutes preservation and then descent before accepting the
repaired hint. Preserve both witnesses in the transcript. In the generic
H5 totals both are invalid hints eligible for repair.

For each width include setup of the individual work directories, scheduling,
search, removal of each producer and the producer-free confirmation in the
wall clock. Each search keeps its own H1 limits. After the pool exits,
reconstruct every packet and rerun the consumer in fresh directories
without workers. Require the exact outcome and witness. Include this last
pass in wall time and report it as `worker_free_ns`, a subset of overhead.
The per-attempt replay costs include the first producer-free confirmation,
but exclude this final pass. Compare both widths' packet histories before
reporting. A failed native search records its trace on stderr and stops
the calibration. A missing slot, no observed overlap, a changed input,
a worker error or any disagreement also prevents a completed report.

## Limits

Tool extraction and version checks precede the experiment. Shared setup,
host caches and running serial first can affect timing. This is a known
two-goal calibration with no model or measured human effort. It does not
estimate human productivity or qualify a release. For a held-out study
supply `compare_workers` with a separate frozen plan, one held-out strategy,
complete end-to-end times including review and integration, and independent
consumer observations. Keep the host, sampling protocol and replay logs
available for audit. Repeat variable searches before interpreting results.
