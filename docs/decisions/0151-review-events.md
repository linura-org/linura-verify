# 0151 · Correlate I16 review events with the exact I15 landing

## Decision

Keep the [I15 pipeline v3](0135-engineering-progress.md) capture and
report formats. The [engineering reader](../../tools/engineering.py)
consumes either complete diagnostic object produced by I16. Preserve the
raw result and the exact capture digest. Keep the two generations of
diagnostic separate.

The old reader required exactly six fields, so it rejected every
[extended I16 record](0146-review-clocks.md). Removing fields would
also misdate some reviews. For [#168](https://github.com/linura-org/linura-verify/pull/168)
the ready event occurred at 22:34:59 UTC on 2027-01-01. The publication
at 22:40:46 ended the review. The object update followed at 22:40:47.
Using the update as the review completion would incorrectly place it
outside the recorded review cycle.

## Capture and replay

1. Preserve the full positive JSON from the existing trusted
   [review diagnostic](0091-independent-review.md#read-only-diagnostic)
   for the exact integrated head and base. Record the authenticated
   trigger and publication as the latest `final_review_start` and
   `final_review_complete` in the [timing history](0103-pipeline-latency.md).
   A missing observation stays unknown. Never strip fields, synthesize
   omitted observations, request another review for measurement or
   rewrite history.
2. Keep the independent checkout, run, proposal, exact review, landing
   and main verification observations required by ADR 0135. Include
   the complete diagnostic as `verification.review`. If these facts
   cannot be established, leave `verification` null. Preserve conflicting
   or failed captures for investigation.
3. Run the existing offline command
   `python3 -I -B tools/throughput.py --pipeline "$main" "$end" "$days" "$directory"`.
   Keep the same input bounds and double read. The valid formats give
   the same matched-merge and outcome counts for equivalent events.
   Changing the raw observations changes the snapshot digest.

The legacy form contains only `diagnostic_only`, `pr`, `head`, `base`,
`comment` and `updated_at`. Retain the inclusive final review interval
check on that last field. The original diagnostic required the content
and object clocks to agree. Do not use this interpretation for new records.

The current form adds exactly eight fields.

- Match `triggered_at` and `completed_at` to the final timing pair,
  second for second. Require `trigger` to be ready or request and a
  positive `trigger_id`. Request and summary IDs share the issue comment
  namespace. Readiness IDs identify issue events. Each identity can
  contribute to just one observed landing.
- Check `created_at` against PR opening and completion. Creation can
  precede a fresh trigger on an existing summary. A tie with the trigger
  cannot establish order. When `last_edited_at` is null, creation,
  publication and update must coincide. Otherwise the last edit equals
  publication and follows creation. There must be a whole second strictly
  between trigger and publication for the required running version.
- Require the update to fall between publication and merge start,
  inclusive. The boolean `separate_update` must agree with the times.
  Use no tolerance. The `displayed_at` map may be empty. Apply the
  existing display grammar and publication bounds independently to each
  present code or security review clock.

Reject partial, contradictory and unknown objects. The projection cannot
authenticate an export, detect deliberate removal of all eight new fields
or recover an absent running version. Its collector must establish live
identity, complete history, clean review, trigger provenance and freshness
using I16. The offline reader imports only pure clock parsing from that
module and makes no service calls. No decision, CI requirement, review
request, qualification or integration policy changes.

## Regressions

Run `python3 -I -B tests/test_engineering.py` and
`python3 -I -B tests/test_review_guard.py`, followed by `make design`.
The [pipeline tests](../../tests/test_engineering.py) use synthetic API
responses through the real I16 JSON writer and I15 CLI reader. Check
edited, unedited, recovery and legacy observations, exact snapshot
binding, a separate metadata update, trigger collisions, malformed
displays, stale pins and missing clocks. These tests run without GitHub.
