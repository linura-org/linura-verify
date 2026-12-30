# 0079 · Exclusive mutable references

## Decision

Add a bounded owner model for exclusive mutable slice leases. A live lease
covers one checked range and permits writes only inside that range. Overlapping
non-empty leases are rejected without changing state. Owner-wide update and
close are blocked by every live lease, including an empty one. Returned,
foreign, stale and forged handles cannot read or write. A closed owner cannot
issue a new lease.

This is deliberately separate from flat immutable views and #97's scoped
immutable reborrowing. It is also separate from unsafe code and from any claim
that the model proves Rust lifetime inference.

## Reproduce

tools/mutable_views.py is pure and bounded. tests/test_mutable_views.py covers
disjoint writes, overlap rejection, empty live handles, owner exclusion,
stale/foreign handles, replacement, invalid inputs and identity changes.

Run:

python3 -I -B -m unittest discover -s tests -p test_mutable_views.py

The result is a model-level diagnostic. Native compiler controls, source
correspondence and release qualification remain separate work.
