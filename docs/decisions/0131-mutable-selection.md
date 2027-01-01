# 0131 · Match Rust split guards to ordered mutable leases

## Decision

[A10](0084-mutable-references.md) uses a registry to reserve mutable spans.
The [Rust implementation](../../profiles/mutable/views.rs) instead computes
two checked endpoints, handles empty views and chooses a split or a
single survivor. Check which leases are granted. A safe implementation can
still deny touching spans or give the wrong request priority.

## Projection

The [adapter](../../tools/pair_program.py) recognizes seven independent
sites in the reviewed module. These are the two end filters, empty
branches, directional split comparisons and overlap fallback. Each site
must occur once. Require the exact reviewed digest after restoring just
those sites to their original spelling. Keep the unmodified file identity
for the real campaign and bind all separate variant bytes to the results.
Changes to the split position, sliced indices or other code require review.

The [interpreter](../../lean/PairProgram.lean) checks addition against a
machine maximum and the current owner size. For an initially live owner
with no loans and any representable size, prove that the approved guards
select exactly the same two presence bits as successive mutable borrows.
An invalid first request leaves the whole owner available. An empty span
can lie inside a nonempty one. Touching positive ranges may coexist.
Overlapping positive ranges give priority to the first request. For two
valid spans admitted together, the existing separation proof gives
distinct absolute indices for every pair of actual elements. Audit all
roots under the existing propositional extensionality policy.

## Reproduction and limits

Run `python3 -I -B tests/test_pair_program.py` for the
[extraction and evidence controls](../../tests/test_pair_program.py).
Run `make check` for the integrated campaign. Check all 128 guard
combinations plus nine projected Rust programs. Only the complete guard
set is accepted. Compare the original and a jointly equivalent spelling
with the registry on 2,278 ordered requests, including overflow at the
64-bit limit. For each of the seven changes compare the exact result
against Lean and the byte oracle at Rust optimization levels 0 and 3.
Exclusive end filters change 352 and 301 cases, omitted empty guards and
strict split comparisons change 15 cases each, and reversed priority
changes 104. Preserve all 24,400 mutable histories, split tests, compiler
diagnostics and independent mixed-loan and helper campaigns.

The result concerns grant decisions in this restricted safe interface.
It assumes extraction, tuple binding, library behavior, and the unchanged
mapping from each split to its returned wrappers. The model does not
establish general slice provenance, lifetime inference or unsafe code
safety. Admission and qualification remain unchanged.
