# 0091. Bind independent Codex review to the submitted revision

> **Current cross-reference.** [I16](../../ROADMAP.md#identifier-inventory) concerns authentication of independent review. The [V7 independence gate](../qualification.md#4-reliability-and-performance) tests whether the minimal release can be reproduced and replayed offline without a worker or project account.

## Decision and present enforcement gap

The FIFO merger requires a fresh, completed, clean independent Codex final
review for every PR head. That includes conflict-free synchronizations,
documentation, test and workflow edits. A short commit prefix in a comment,
a reaction, a previous approval, author testimony or a job declared in the
PR cannot satisfy the requirement. Internal review and proof replay remain
separate obligations.

The active GitHub ruleset requires an up-to-date branch, both Actions checks
(`Repository checks (head)` and `Repository checks (merge)`), resolved
threads and squash-only integration. It has no bypass actors. Formal approval
count remains zero until an eligible independent approver is operational.
The Codex connector can write review comments but has read-only check and
status permissions. **GitHub alone can still accept an otherwise eligible
merge without Codex review.** It also does not enforce our FIFO order or
successful verification of the preceding main push. These controls depend
on the merger and disciplined use of that path. No new required context,
App, secrets, workflow, plan change or policy exception is introduced here.

## Read-only diagnostic

From an independently inspected, trusted checkout, use an already authenticated
GitHub CLI with read access. Supply the live PR number, exact head and current
main commit obtained separately. Do not execute code from a candidate checkout
with credentials. Never enter credentials as arguments.

```sh
python3 -I -B tools/review_guard.py "$PR" "$HEAD_SHA" "$MAIN_SHA"
```

[ADR 0146](0146-review-clocks.md) records the current timestamp checks
and interrupted-request procedure. [The reader](../../tools/review_guard.py)
repeats the PR, main, discussion, timeline and GraphQL checks. Require
bot 199175422 and App 1144995, the current full head and clean completion
of both review channels, except for an entirely inactive security channel.
It distinguishes publication from a later object update. Missing, stale,
contradictory or unfamiliar records yield no positive diagnostic. The
reader declines a full page of 100 REST comments or timeline events.
In that case hold and inspect the complete paginated data independently.

Success identifies one observed review. This tool cannot authenticate its own
execution, prove current ancestry, settle objections, validate a CI checkout,
or detect all same-SHA reuse. It never writes to GitHub. Output has no
validity as a saved credential, qualification artifact or merge instruction.
Neither the diagnostic nor the network is required for offline verification.

## Future independent publisher

1. An independent administrator controls a dedicated GitHub App, its signing
   material, a pinned deployment outside this repository, and its update
   process. Install only on this repository with minimal metadata, issue,
   pull request, Actions and content reads, plus only the required check or
   status publishing permissions. No merge, contents write, administration
   or bypass rights. No secrets or publisher inputs in author-controlled
   jobs. Never execute submitted code in this service. Do not accept PR
   supplied verdicts, trusted identities, workflow files or review.
2. Serialize reconciliation by repository and SHA. Authenticate events and
   deduplicate deliveries. Refetch the full current GitHub state on open,
   reopen, synchronization, draft transition, base changes, review or comment
   edits and deletions, check completion, reruns and main pushes. Reconcile
   periodically after missed events. Reject partial pages, ambiguous duplicate
   heads, outdated attempts, stale review generations, findings, outstanding
   requests and objections. Require current independent review after any
   head transition, including a return to a previous SHA. Compare issue
   history and editor identity with the official review on the correct PR.
3. Bind a decision to repository ID, PR, head generation, base, proposed
   merge SHA, parents and tree, review identity and version, and policy
   revision. Recheck before and after each write. Publish only one named
   context from the dedicated App. Revoke outdated success on changed
   evidence. Withhold approval on errors and use an explicit blocking
   state for revocation. Never use skipped or neutral. Avoid an aggregate
   check that waits for itself. Deduplicate unchanged writes.
4. Keep both CI contexts mandatory and separate. The merger independently
   checks the reserved FIFO front, latest successful main push, two current
   jobs and their exact checked-out commits, run attempts and complete
   offline workloads. The merge job's advertised head SHA alone does not
   identify the tested merge commit. Require fresh live review and rule
   checks immediately before squash with the expected head. Compare the
   landed parent and tree to the tested result and block the next merge
   until that exact main push succeeds. No speculative result, cached
   verdict or model judgment can discharge replay, trusted computing base
   audits or qualification.
5. GitHub statuses have no automatic expiry. Publisher outages, same-SHA
   reuse and races can leave an earlier success visible. Keep the independent
   merge-time read and serialized writer. Do not claim atomic enforcement
   while out-of-band merges or stale success remain possible.

## Activation criteria

First shadow the decision on real PRs without requiring it. Exercise clean
and stale syncs, malicious lookalike names, wrong publishing App, edited or
deleted summaries, failed and canceled reruns, base movement, duplicate
heads, replayed deliveries, incomplete responses, outages and recovery.
Test the actual GitHub merge box with both current jobs, including
[test-merge precedence](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks).
Prove a PR author cannot produce the accepted context or change the publisher.
Verify the dedicated App is available as the
[expected source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
Require independent review of the deployment and end-to-end results before
activation. Retain all existing protections. Until these criteria are met,
leave the context optional and enforce review through the merger.
