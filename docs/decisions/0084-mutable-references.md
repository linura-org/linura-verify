# 0084 · Write through disjoint mutable leases

> **Current cross-reference.** A10 enforces exclusive leases. Returning an [A9 shared view](0044-shared-views.md) follows a different rule because shared ranges can overlap.

## Decision

Use one initialized owner and a registry of outstanding mutable slices. Each successful request receives a fresh handle for a half-open range within the owner. Refuse a request if it shares a byte with any current lease. An empty span has no byte indices, even when it lies strictly inside another span. It still excludes owner-wide update and close until returned. A refused acquisition leaves the state unchanged.

Write through a live lease using an index relative to its start. Change only that byte. Reads and writes outside the lease fail. A returned handle stays expired and a closed owner issues no new leases. The two-request experiment processes the requests from left to right. A rejected second request leaves the first usable. A rejected first request still permits a valid second one.

## Proof and scope

The [Lean model](../../lean/MutableViews.lean) reuses [SliceBounds](../../lean/SliceBounds.lean) indices and the registry, owner exclusion and serial discipline of [shared views](0044-shared-views.md). Begin with an empty registry. Use only the mutable profile's guarded `borrow`, lease `write`, return, owner update and close transitions. Direct shared acquisition permits overlaps and is outside this history. Handles are names within a single owner incarnation. They rely on unique owner identities and non-reused natural serials.

* `distinct` proves that two separated spans cannot index the same byte. `borrowExact` checks a live owner's eligible range against the outstanding spans.
* `invariant` proves that the registry keeps distinct serials separated and never reactivates an expired handle after any finite run. `noRevival` rules out reading, writing and returning a retired handle again.
* `commit` proves the exact update and preservation of every other index. `otherRead` preserves the result of every read through another live lease. The existing `blocked` theorem excludes owner-wide update and close for every registered lease.

The [Python model](../../tools/mutable_views.py) limits the owner's length to 256 bytes. This bound applies to storage length only. It places no limit on the number of empty leases. A caller follows one immutable history and retains the actual issued objects. Matching a serial, reconstructing an equal token or issuing a new owner with the same numeric ID cannot substitute for an issued object. Replay reconstructs handles from successful requests in order. The structural `subject` digest omits object identity and cannot authenticate handles, import a registry or distinguish equal independent histories. Forgery checks here are local Python regressions. The Lean model assumes well-scoped names.

## Offline comparison

Use `python3 -I -B -m unittest discover -s tests -p test_mutable_views.py` for the [isolated tests](../../tests/test_mutable_views.py). Run `make design` for repository regressions and `make check` with the pinned tools. The [Lean driver](../../lean/MutableViewsTests.lean) checks the proof roots under the existing `propext` allowance.

The [safe Rust implementation](../../profiles/mutable/views.rs) takes a pair of requests and splits the owner with `split_at_mut` for disjoint nonempty ranges. An empty handle carries the borrow lifetime but holds no byte reference. The [driver](../../profiles/mutable/corpus.rs) keeps the handles live until explicit release. Rust can also end a borrow earlier at last use. The compiler controls always include a subsequent use.

The [harness](../../tools/mutable_checks.py) runs 24,400 histories. For sizes zero through four, vary both ranges and the probe index independently from zero through size plus one. Try both return orders. Compare Lean and both Rust optimization levels against Python. Retain the presence and bytes of both handles before and after each write, the surviving handle after one return, the full data after both returns and the final owner write. The Python regressions independently compare 2,274 pairs against sets of occupied indices. The Rust tests include a 256-byte owner, checked host-index overflow and an empty span inside a live full span.

Require one valid release sequence to compile. Check the exact pinned diagnostics for reading or moving the owner with an empty lease live (E0502 and E0505), reusing a consumed lease (E0382) and escaping a local owner (E0515). Bind `mutable.model`, `mutable.rust` and `mutable.controls` to the same source, compiler, cases and expected transcript identities.

This experiment excludes mixed shared and mutable registries, reborrowing, unsafe code, concurrency and arbitrary Rust lifetime inference. The differential results assume the test transport, compiler, standard library and host. No theorem links the Rust source or binary to the model. The diagnostic has no public admission or release role. Follow [checker migration](0010-local-trust.md#migration-and-evaluation) for the changed native harness identity.
