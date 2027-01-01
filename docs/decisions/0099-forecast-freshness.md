# 0099 · Discard a superseded FIFO forecast

> **Current cross-reference.** I12 discards forecasts when their queue changes. The [I16 review requirement](0091-independent-review.md) still applies to the actual integration head.

## Decision

A draft can arrive while a [combined build](../predictive-integration.md#predictive-build)
runs. The previous workflow exposed the tree prediction before that build,
then failed a file comparison if any PR had changed. Holding publication
of new drafts until that comparison would serialize unrelated work.

Give the [trusted wrapper](../../tools/forecast_snapshot.sh) three
outcomes. Report an unchanged snapshot, discard a confirmed change, or
fail on an error. Hold both reports until the last observation. Do not
reuse a still-matching prefix of a changed queue.

## Boundaries

1. Read all open PR pages, then the main revision. Preserve a page for
   the empty queue. Validate the projected API response before comparing
   identities. A failed API process invalidates even well-formed output.
   If the last page has 100 entries, require an explicit empty next
   page. Reject a missing response, a failed probe or extra rows.
   After the first complete observation, refresh remote-tracking refs
   together from the public HTTPS origin. Use no credentials or hooks.
   Keep the main checkout fixed. Check the original pin and resample
   the complete queue and main before predicting. This covers a branch
   created between checkout and initial capture. A failed fetch remains
   a failure even if the queue also changed.
2. Run the existing predictor without a token. Its local `blocked` status
   also covers execution and preflight failures. The workflow propagates
   those errors before resampling, including an unavailable checkout ref.
   Only recognized queue constraints such as conflicts can yield a blocked
   diagnostic. Unknown failures stop publication. Sample again. A matching
   snapshot emits a digest of the initial canonical rows to the next
   steps. A discard emits only a notice, so no build begins.
3. Build the first pair with the original sandbox and timeout. A failure
   ends the job. Do not run the release step on failure.
4. Check the trusted checkout and the exact bytes of both report files
   against SHA-256 digests passed independently through the producing
   steps' outputs. Keep the verified bytes in memory. Read fresh queue
   and main identities. Check the initial local input against its digest
   before classifying drift. Publish both reports only on an exact match.

The digest detects local input changes. The workflow pins main separately.
Neither mechanism provides authentication of candidates or atomic remote
reads. A change after publication invalidates any diagnostic use of the
report. The next main push starts a fresh forecast. Automatic retries on
every draft would consume runners needed for the mandatory checks.

## Scope

The [controls](../../tests/test_forecast_freshness.py) cover moved main,
queue edits beyond the head, malformed or failed reads, a changed local
input and an unchanged blocked prediction. The
[build tests](../../tests/test_forecast_build.py) continue to require
sandbox failure, timeout and tree changes to stop the build.

Only advisory publication changes. Required head, proposed merge and
main verification, independent review, FIFO order, offline replay,
trust audits and qualification requirements retain their existing owners.
