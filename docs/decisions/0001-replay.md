# ADR 0001 — Independent replay

Proposed in the initial design.

## Context

An organization may receive Rust source and proofs from a contractor, a CI job or an AI agent. The recipient needs to apply its own specification and trust policy, even when the original producer is unavailable.

## Decision

Keep search and checking separate. A local evaluator reconstructs the obligations for each target from independently supplied inputs. Replay must work offline with the producer, caches and network removed. The CLI, editor tasks and CI call the same underlying checks.

A successful producer report, a signature or several tools agreeing can help investigate a result. None discharges an obligation by itself. Requiring a hosted checker would also make an offline review depend on a service and its current policy.

## Consequences

Portable evidence has a storage cost. The checker needs a controlled set of imports, explicit trust dependencies and a way to reject unsupported proof formats. Changes to trusted components can invalidate prior results. The [qualification matrix](../qualification.md#2-adversarial-qualification-matrix) covers clean replay, unavailable producers, stale state and cross-target substitution.

The current Python examples illustrate parts of this decision. Implementation and qualification of the evaluator remain on the [roadmap](../../ROADMAP.md).
