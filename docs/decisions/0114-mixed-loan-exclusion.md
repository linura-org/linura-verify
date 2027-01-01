# 0114 · Check mixed shared and mutable loan exclusion

## Decision

Check A10 at the boundary between the existing [shared view](0044-shared-views.md)
and [mutable lease](0084-mutable-references.md) APIs. Each call borrows the same
whole owner. A shared loan permits another shared loan. A mutable loan excludes
either kind, and a shared loan excludes a mutable loan. Releasing the sole live
loan permits the other kind. An owner update is blocked while either loan is
live. The disjoint split within a single call to `pair` remains valid.

## Replay

The Python model checks eight routes, including both same-kind acquisitions,
both mixed orders, both release orders and both owner updates. The dedicated
[caller](../../profiles/mixed_loans/mixed.rs) stages the original view modules
under different names. Its debug and optimized builds check overlapping shared
reads, release before mutable acquisition, writes through the lease, explicit
empty lease release and a fresh shared read after the write. Both builds must
print the final owner bytes `9 7`.

A separate valid compiler control uses two shared loans. Five negative controls
use the original loan after the attempted call to prevent early lifetime end.
The two mixed orders and update during a shared loan require E0502. A second
mutable loan and update during a mutable loan require E0499. Wrong locations,
additional errors and unexpected success fail the check. The offline group 7
replay measures `mixed.model`, `mixed.rust` and `mixed.controls` against the
same source identity, routes, controls and expected bytes.

## Scope and limits

These diagnostics depend on Rust 2024 compiler behavior and bounded examples.
General lifetime inference, source correspondence, unsafe aliasing, panic
paths, concurrency and qualification remain open. No negative example runs
as an executable. No claim follows from a printed identifier.

Run the model and measurement regressions with:

```sh
python3 -I -B -m unittest discover -s tests -p 'test_mixed_loans.py'
```

Run `make check` with the pinned tools for the full offline replay.
