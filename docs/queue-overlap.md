# Reviewing the entire open queue

This I12 diagnostic identifies work that can proceed alongside the [FIFO prediction](predictive-integration.md). It cannot reserve a PR or authorize a merge.

A conflicting first PR can leave later work invisible in an ordered integration
trial. Use the [queue scan](../tools/queue_overlap.py) to locate likely review
work throughout the queue, including drafts, while maintaining FIFO order.

The [advisory workflow](../.github/workflows/queue-overlap.yml) runs one short
standard Linux job when CI is requested for a PR or a main push in a public
repository. It uses up to two low-priority local workers on that runner. A new request cancels
the previous scan only. The build jobs keep
their own concurrency and remain mandatory. The scan does not change account
limits or the merge queue. It can wait if all available runners are busy.

## Reproduce an observation

From a trusted, complete Git checkout with current remote tracking refs, save a
JSON array of all open PRs sorted by increasing number. Each row has five
fields in order. Supply the PR number, source repository name including owner,
branch, full head commit ID and target branch. Include forks in the input.
Unsupported rows invalidate the scan. Use the same snapshot as the FIFO
forecast, with no candidate checkout or network access during the scan.

```sh
python3 -I -B tools/queue_overlap.py --prepare --budgeted "$repository" "$base_sha" < queue.json
```

Omit both switches for the original overlap report alone. The command checks
local refs before and after the scan and again after each pair of workers.
The workflow compares complete paginated
remote snapshots on either side of the command and checks main while collecting
each snapshot. A changed queue or base discards the result. A new push,
reordering, closure or later base change invalidates every earlier report.
The [shared capture](../tools/forecast_snapshot.sh) emits a discard notice
without publishing any report only on valid live drift. It requires a final
short or empty page, probing one extra page when the last contains exactly
100 rows. A failed API call, incomplete pagination, malformed identity, lost
local input or worker failure stops the job even when main has changed.
Recheck against GitHub immediately before using any observation. These reads
cannot guarantee an atomic snapshot. A queue change without a new CI request
may require a fresh manual scan. Never use an old successful run as a fallback.

## Read the report

- `shared_with_main` lists paths edited on both sides since the unique merge
  base. Inspect each site for lost hooks, validations and measurements.
- `shared_with_earlier` counts overlapping paths with each earlier PR.
  Deleting or renaming a file also touches its old path.
- `contains_heads` identifies other submitted commits in this history outside
  main. `reversed_dependencies` highlights a later PR already contained in an
  earlier one. Check the stack before scheduling any integration.
- `competing_decisions` highlights distinct paths claiming the same numeric
  decision ID, including an ID already on main. A shared path in a stack
  counts once. A rename can flag an existing ID even when the old path will
  be removed. Check the resulting tree before changing the number.

## Parallel preparation

The first two positions stay with the FIFO forecast. Among later positions,
the scheduler defers heads containing another queued head, the other end of
a reversed dependency, competing decision claims and changes touching any
earlier PR’s paths. It also defers changes to known consumers of a shared
contract or generated output edited earlier in the queue. The report lists
each candidate’s `preparation` in queue order.

- `semantic_after` lists earlier work on the same Python module, test or
  corresponding Lean model, or a known shared replay, measurement, execution
  or forecast contract. `generated_after` covers the registry and status
  outputs, the pinned Lean bundle and Cargo lockfile. Maintain these
  [reviewed groups](../tools/queue_overlap.py) when producers change.
  These are path-based hints, not a complete import graph. The scan uses
  trusted scheduling rules and never loads configuration from a PR.
- `chain_length` counts the longest downstream chain including this PR,
  using earlier-to-later stack, shared-path, semantic and generated edges.
  It estimates dependent work in PRs, without predicting wall time. A
  reversed stack stays blocked for review and cannot reverse FIFO edges.
- Each scan has at most two waves of two workers. Two heads whose
  `resources` share a Lean, Rust or Actions workload use different waves.
  The first slot rotates through all eligible heads using the workflow run
  number. Other slots prefer longer chains, earlier four-candidate FIFO
  windows, smaller `estimated_ms` within a window and then lower PR numbers.
  Window membership uses eligible work in the original order, before
  rotation. See [the calibration](decisions/0102-budgeted-preparation.md).
  The rotation always wins, even for expensive candidates.
  `wave` records the resulting placement. A full schedule defers work as
  `batch_limit`, and an unavailable resource as `resource_limit`.

For a stable queue of N eligible heads, N consecutive completed turns cover
every eligible head, including one that always contends for a slot. No bound
applies across canceled scans or changing membership. To reproduce a turn,
set `LINURA_QUEUE_TURN` to the recorded `preparation_turn` (default 1) before
running the command. The hosted `--budgeted` mode uses one worker during
memory pressure or when the [suite's capacity](../tools/suite.py) permits
fewer than three slots. Without `--budgeted` a fixed two-worker plan is
available on a dedicated diagnostic machine. Check `workers` before comparing
two runs. No queue state or results persist between turns.
The scheduling order affects only speculative work. Edits also made on
main stay visible for an actual merge attempt.

Each [worker](../tools/queue_preflight.py) uses the [forecast's Git routines](../tools/predict_integration.py)
to prepare one hypothetical squash directly on the same pinned main. It
writes only to private temporary storage, with no candidate checkout,
candidate execution or network fetch. It checks the resulting tree for
Python syntax, decision IDs and Git diff whitespace and conflict markers.

- `deferred` gives the scheduling reason. No merge was attempted.
- `blocked` gives a local issue such as a conflict, invalid source tree or
  syntax error. Other independent heads can still be checked.
- `checked` includes the hypothetical tree ID, source bytes and static check
  counts. It excludes every other open PR, even earlier positions. The
  stored observation applies only to the base and complete queue reported
  alongside it. Never reuse that tree as the anticipated FIFO result.

Each checked candidate also records `syntax.parsed` and `syntax.shared`
in distinct blobs. Only successful parses in the first wave can contribute
to sharing in the second wave. Both waves check every path and mode,
including each occurrence of a repeated blob. The prediction ID binds
this schedule and result to the complete queue, source and base trees,
dependencies, trusted drivers, workflows, compiler pins and local Git and
Python identities. Any difference requires a fresh observation.

Path overlap is a review hint. Disjoint paths can still change semantics.
Preparation cannot approve, merge, skip checks or qualify any build. Keep
integration serialized. Apply the [review procedure](../CONTRIBUTING.md#review)
to the actual head and proposed merge, including independent review, clean
replay and a check of the actual squash parent and tree.

## Limits

Use at most 100 unique same-repository heads against main, SHA-1 Git object
IDs, UTF-8 paths, simple ASCII branch names and at most 128 KiB of input.
The scan requires a trusted local Git installation and enough temporary
space for its command output. Each Git command in the overlap scan has a
20 second deadline and at most 1 MiB of output is accepted. The scan bounds
unmerged history to 4,096 commits
per candidate, individual inventories to 8,192 paths and retained change sets
to 65,536 paths. A missing ref, truncated history, ambiguous base, malformed
input, timeout or exceeded limit produces no usable report.

Parallel preparation requires Linux, GNU `timeout` and Git with `merge-tree --write-tree`.
The [source inventory](../tools/predict_build.py) bounds main, the head and
their merge base before merging, then the merged tree before static checks.
Each tree allows up to 2,048 entries, 16 path components, 1 MiB per file
and 32 MiB of files. Paths use simple ASCII components. Symlinks and
submodules are unsupported. Each worker has 58 seconds plus a two-second
termination grace period and a 768 MiB
address-space limit per process. Forecast Git commands have 30 seconds.
The workflow allows 210 seconds for the entire local command inside the
five-minute job. A worker crash, infrastructure failure or timeout discards
the report. No partial check contributes to CI or release qualification.
