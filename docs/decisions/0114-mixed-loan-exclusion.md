# 0114 · Check mixed shared and mutable loan exclusion

## Decision

Add a small caller-level boundary check for a shared loan and a mutable lease.
Either loan excludes the other while it is live; releasing the first loan
permits the other kind. An owner-wide update is also rejected while either
loan is live.

The Python model enumerates both acquisition orders, both release-then-acquire
routes, and both owner-update failures. `profiles/mutable/mixed.rs` is the
positive Rust caller: it releases a shared view before taking a mutable lease,
writes through the lease, and retains the empty lease until explicit release.
The negative routes remain compiler controls and are not represented as a
successful runtime result.

## Scope and limits

This is a diagnostic Rust correspondence fixture, not a proof of general
lifetime inference, unsafe aliasing, panic/unwind behavior, concurrency or
platform qualification. It keeps shared and mutable histories distinct and
does not infer safety from matching token fields or printed identifiers.

Reproduce the focused model regression with:

```text
python3 -I -B -m unittest discover -s tests -p 'test_mixed_loans.py'
```
