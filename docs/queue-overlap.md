# Reviewing the entire open queue

A conflicting first PR can leave later work invisible in an ordered integration
trial. Use the [queue scan](../tools/queue_overlap.py) to locate likely review
work throughout the queue, including drafts, while maintaining FIFO order.

The [advisory workflow](../.github/workflows/queue-overlap.yml) runs one short
standard Linux job when CI is requested for a PR or a main push in a public
repository. A new request cancels the previous scan only. The build jobs keep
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
python3 -I -B tools/queue_overlap.py "$repository" "$base_sha" < queue.json
```

The command checks local refs twice. The workflow compares complete paginated
remote snapshots on either side of the command and checks main while collecting
each snapshot. A changed queue or base discards the result. A new push,
reordering, closure or later base change invalidates every earlier report.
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

Path overlap is a review hint. Disjoint paths can still change semantics.
The scan neither predicts the squash tree nor infers every dependency. It
runs no candidate code, holds no write permission and cannot approve, merge,
skip checks or qualify any build. Apply the [review procedure](../CONTRIBUTING.md#review)
to the actual head and proposed merge, including independent review, clean
replay and a check of the actual squash parent and tree.

## Limits

Use at most 100 unique same-repository heads against main, SHA-1 Git object
IDs, UTF-8 paths, simple ASCII branch names and at most 128 KiB of input.
The scan requires a trusted local Git installation and enough temporary
space for its command output. Each command has a 20 second deadline and at
most 1 MiB of output is accepted. It bounds unmerged history to 4,096 commits
per candidate, individual inventories to 8,192 paths and retained change sets
to 65,536 paths. A missing ref, truncated history, ambiguous base, malformed
input, timeout or exceeded limit produces no usable report.
