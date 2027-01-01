# 0136 · Bound distributed repair by one writer history

## Decision

E8 needs a small, explicit protocol boundary before any claim about distributed
delivery. This diagnostic models two replicas receiving ordered commands under
reordering, duplication, gaps, partitions, and conflicting epochs. A replica
advances only at its next slot. Replaying the same slot and bytes is a duplicate;
different bytes or an epoch is a conflict. A repair may fill only prefixes that
are compatible with one pinned writer history. It never overwrites a committed
conflict or invents a missing command.

The Python adapter in `tools/distributed_protocol.py` is intentionally separate
from the evidence store and from the existing retry and replicated-retry
experiments. It enumerates nine bounded cases, computes a deterministic result
for each replica, and binds the report to canonical corpus and observation
digests. The CLI emits diagnostic JSON only.

## Acceptance and controls

`python3 -I -B -m unittest discover -s tests -p 'test_distributed_protocol.py'`
checks the next-slot rule, duplicate idempotence, gap and conflict rejection,
epoch separation, safe catch-up, unsafe fork and input immutability. It also
runs the real CLI and asserts that a mutation changes the corpus digest. The
positive and negative controls are required in the same campaign.

This is not consensus, leader election, network authentication, availability,
durability, or a physical replication result. A safe result requires the caller
to supply one trusted writer history; a failed premise is a rejected diagnostic,
not an alternative repair. The model does not qualify a distributed system,
authorize replay, or change any release gate. A future implementation must bind
message authentication, persistence and progress separately.

