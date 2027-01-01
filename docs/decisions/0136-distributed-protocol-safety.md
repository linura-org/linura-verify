# 0136 · Bound distributed repair by one writer history

## Decision

[E7](0074-replicated-retries.md) checks one replica's delivery and repair
against an ordered writer. It can replay successful peers while another
peer has a stale prefix or a missing publication. E8 adds a separate
decision for an explicitly supplied membership. Expose a result only
when every committed prefix matches the same writer and every missing
slot can publish. No repair is returned on partial success.

The [adapter](../../tools/distributed_protocol.py) tags every payload with
its epoch before using the existing E6 slot decision. A changed epoch at
one slot is a conflict even when application bytes are identical.
Rejected attempts do not change the committed log. The publication
decision checks committed prefixes, not every message ever received.
It assumes a single pinned writer and explicit membership. Epochs identify
commands and do not implement a clock or elect a leader.

## Proof and replay

The [Lean consumer](../../lean/DistributedProtocol.lean) encodes the
epoch and payload injectively. It evaluates the E7 applicability test
for each peer starting at its committed log. A per-slot Boolean denotes
at least one publishing repair attempt. E8 collapses this observation
into a representative E7 retry with a restart. Missing slots require a
successful attempt. Already committed slots do not.

For any deterministic application, an accepted batch is nonempty,
preserves every prefix and restores each member to the writer's exact
state. The proof uses E7's checked repair theorem. A single ineligible
member withholds the entire result. Audit the transitive proof roots
under the existing propositional extensionality allowance.

Run `python3 -I -B tools/distributed_protocol.py` for the nine delivery
examples and `python3 -I -B tests/test_distributed_protocol.py` for the
[controls](../../tests/test_distributed_protocol.py). The bounded adapter
accepts one to 16 peers, at most 64 slots, 128 deliveries per peer, up to
64 payload bytes and epochs from 1 through 255. Validate all observations
before returning a decision.

Run `make check` for the `replica.publication` phase. Reuse the committed
logs and repair attempts of all 385 [E7 histories](../../tools/replicated_retry.py)
at epoch one. Include the nine delivery examples and four three-member
controls for partial publication, conflicting bytes and changed epochs.
Compare every resulting log and command count or refusal against Lean.
The campaign publishes 337 batches and withholds 61. Bind the input,
result, checker and upstream E7 observations in the measured record.

## Limits

This is an experimental model and finite adapter comparison. It assumes
accurate extraction, trusted writer, intact state, complete membership,
faithful publication observations and transport. It does not establish
Rust correspondence, physical atomic delivery, consensus, authentication,
durability, liveness or availability. It has no evidence-store, admission
or release authority.
