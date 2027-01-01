# 0146 · Authenticate the review generation and its completion time

## Decision

Keep the [I16 merger policy](0091-independent-review.md) and its
[read-only diagnostic](../../tools/review_guard.py). The original reader
required an edited comment's last edit and object update to have identical
timestamps. Those fields describe different events. Continue requiring
exact agreement between independent observations of **the same event**.
Never add a clock tolerance, prefer one conflicting source or use a
later metadata update to refresh old content.

| Event | Required evidence | Diagnostic field |
| --- | --- | --- |
| Comment creation | [REST comment](https://docs.github.com/en/rest/issues/comments) `created_at`, [timeline comment](https://docs.github.com/en/rest/issues/timeline) creation and [IssueComment](https://docs.github.com/en/graphql/reference/issues#issuecomment) `createdAt` agree. For edited comments the original version's `editedAt` also agrees. | `created_at` |
| Content publication | `lastEditedAt` agrees with the latest [UserContentEdit](https://docs.github.com/en/graphql/reference/users#usercontentedit) `editedAt`. Require the actual final body. For an unedited summary use creation and require no editor, history or separate update. | `last_edited_at`, `completed_at` |
| Object update | REST and timeline `updated_at` agree with GraphQL `updatedAt`. An update cannot precede content publication. | `updated_at`, `separate_update` |
| Connector display | A present review row must have a consistent status, commit prefix, trigger and UTC display. Its fractional clock does not date the GitHub edit. | `displayed_at` |

For example, the [summary on #128](https://github.com/linura-org/linura-verify/pull/128#issuecomment-8271979601)
displayed 03:25:35.196288 UTC on 2027-01-01. The content edit was at
03:25:35 and the object update at 03:25:36. REST and GraphQL agreed about
the update. The original history object was recorded during that first
edit. Its `editedAt` still dated the original content to 03:20:49.
GitHub documents `diff` as a summary. Accept only the observed complete
review format and exact final bytes. Hold on partial patches or redaction.

GitHub event fields use UTC seconds here. The optional display can include
up to six fractional digits. Keep that value intact. A display in a later
second than publication, at or before the trigger's second, or with
reversed progress is inconsistent. Do not infer publication from a
rendered time, commit prefix, receipt or reaction. A visible review row
with a missing or damaged clock is incomplete. `completed_at` records
the authenticated publication of a completed review. It does not measure
the connector's internal finish instant.

## A fresh observation

For each of two reads, check live main and the open, ready, same-repository
PR before and after the observation. Bind the PR node, number, branch names
and full base and head in GraphQL. Require a unique matching summary in
both REST comments and the timeline. Check the [existing bot and App
identities](0091-independent-review.md#read-only-diagnostic), including the
timeline actor and user. Bind the REST ID through GraphQL's decimal
`fullDatabaseId` and also check the opaque node ID. Require the same bot
on every version and a complete, strictly ordered history with distinct
edit IDs. Hold on a full REST page, partial GraphQL result, hidden comment,
missing original edit, unknown format, interrupted read or change between
reads. Compare the full comment ID and body inventory with the timeline.
Require a stable ordered event history across observations. Timestamps
and timeline order must agree on whether creation preceded or followed
the trigger. A reused summary can predate a request and acquire a fresh
generation through authenticated edits. Restart from the beginning after
eventual consistency settles.
Never combine an earlier successful field with a later partial observation.

Use the current head's last commit event and the subsequent
[ready event](https://docs.github.com/en/rest/using-the-rest-api/issue-event-types#ready_for_review)
or a unique live review request. A manual request is a trigger only.
Require an unedited, visible PR-author request on this PR and confirm the
actor through both APIs. A bare legacy request can follow a new head.
A recovery after readiness must also name the exact head and base.
Reject conflicting commands, unaccounted security review requests or
later branch transitions. Hold on ties
that cannot establish order at the reported precision.

For edited summaries require a distinct running and clean completed state
for the exact revision after the trigger. Every active channel must finish
without findings. An inactive security channel remains null. Historical
versions cannot supply current results. Preserve the single unedited
summary path only with authenticated creation after the applicable
trigger. Recovery requires a fresh transition.

## Restart without a second request

1. Reconcile the reserved PR, base, head, proposed tree, readiness and all
   current events. Check for an already submitted request before any
   action. If submission may have succeeded but its identity is uncertain,
   hold. This diagnostic never sends requests.
2. If the merger already knows the request ID, retain that ID across
   interruption. From the trusted checkout described in
   [ADR 0091](0091-independent-review.md#read-only-diagnostic) run
   `python3 -I -B tools/review_guard.py "$PR" "$HEAD_SHA" "$MAIN_SHA" --request-id "$REQUEST_ID"`.
   Require that exact live request. Wait on a running review. Missing,
   edited, conflicting or deleted evidence cannot authorize a retry.
3. For the [single recovery on #152](https://github.com/linura-org/linura-verify/pull/152#issuecomment-8279214288),
   a previous same-head completion at 10:26:32 preceded the request at
   10:45:37 UTC. The same comment showed a new running version at 10:45:52
   and completion at 10:48:29. Only the latter generation could qualify.
   Recheck the live review again at integration.

The original three positional arguments and `observe` result are retained.
The JSON output keeps `updated_at` and adds separate clocks and the
trigger identity. Nonzero exit means no positive observation.
Run `python3 -I -B tests/test_review_guard.py` for the
[offline regressions](../../tests/test_review_guard.py). They use synthetic
identities, never credentials, live requests or candidate-executed API calls.

Two consistent reads cannot provide an atomic snapshot, authenticate the
running checkout or rule out every invisible change and return to the same
SHA. The merger still checks generation history, outstanding requests,
threads, findings, ancestry, CI and exact proposed tree independently.
Ambiguity holds FIFO. The publisher gap, protection settings, verification
authority and release requirements remain unchanged.
