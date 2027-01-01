# 0082 · Reborrow immutable spans within a parent scope

> **Current cross-reference.** A11 restricts the lifetime of a child view within an [A9 shared loan](0044-shared-views.md). [A10](0084-mutable-references.md) addresses exclusive access.

## Decision

[Shared views](0044-shared-views.md) permit independent loans with arbitrary release order. Add one scoped path for a different use case. A caller lends part of its current view to a helper, which may lend a smaller view to another helper. All ancestors remain readable. The newest loan must return before its parent can issue a sibling or return.

Use the same owner, registry, typed spans and monotone serials. Enter the first scope relative to the entire live owner. Subsequent offsets count from the top span. With a four-byte owner, a parent starting at index 1 of length 1 has a valid empty child at relative offset 1. Requesting one byte there fails even though absolute index 2 is inside the owner. Returning an empty child still requires its own live handle.

## Proof boundary

The [Lean model](../../lean/SpanReborrow.lean) starts at an empty path and advances through successful `enter` and `finish` calls. Refusals leave the prior state unchanged. A well-formed path lists live loans in decreasing serial order. Containment follows from entering through the checked transition. A manually assembled list of live serials alone supplies no evidence of containment.

* `contained` bounds the translated span inside its parent. `childExact` derives a bounded relative span for every successful nested entry and equates each child read to the corresponding parent read or an out-of-range result.
* `validEnter` and `validFinish` preserve the live ordered path and project each change onto an existing shared-view step. `early` denies release of an ancestor. `locked` excludes owner updates and close while any loan on the path is live.
* `validFinish` preserves every remaining ancestor's reads. `staysExpired` proves that subsequent shared-view histories cannot restore a retired key. `unresolved` refuses further descent or return through a missing top loan.

The scoped protocol assumes its path controls the lifetime of those handles. Interleaving a direct flat release of a scoped ancestor is outside this protocol. The flat API retains its existing semantics and replay. The model covers arbitrary finite paths on one unique owner incarnation. Simultaneous child branches, mutable subloans, owner replacement, raw pointers and interference remain outside this experiment.

## Offline comparison

Run `make design` for the [regressions](../../tests/test_span_reborrow.py) and `make check` with the pinned tools. The [Lean driver](../../lean/SpanReborrowTests.lean) audits the proof roots under the existing `propext` allowance. The [safe Rust method](../../profiles/borrow/views.rs) borrows the parent wrapper and reuses the checked subslice operation on its contents. Its output lifetime is tied to that borrow. The model requires explicit returns, whereas Rust may end a borrow earlier at last use.

The [comparison](../../tools/span_reborrow.py) builds the [Rust fixture](../../profiles/reborrow/corpus.rs) with overflow checks at optimization levels 0 and 3. Python uses successive slices. Compare 15,170 histories covering owner sizes zero through four, invalid and empty spans, three generations of reads, returns, sequential siblings and an owner update. Of these, 616 request a child whose translated extent fits the owner but exceeds the parent. Distinguish an absent loan, a live loan with an out-of-range read and a successful byte. Rust also challenges offset overflow at the largest host index.

Compile a valid child-first return sequence and require four diagnostic controls at the reviewed source locations. Reject owner mutation despite a live empty child (E0502), consuming the parent before the child's final use (E0505), reusing a consumed child (E0382) and escaping a locally created parent wrapper (E0515). The original 24,400 independent-loan histories and their controls remain required. Bind `reborrow.model`, `reborrow.rust` and `reborrow.controls` to the same sources, tool settings, inputs and expected observations.

Compiler diagnostics and differential examples depend on the pinned compiler, standard library, host and harness. They supply no general proof of Rust lifetime inference or correspondence with the Lean model. These results have no release or policy authority. Follow [checker migration](0010-local-trust.md#migration-and-evaluation) for the changed native harness identity.
