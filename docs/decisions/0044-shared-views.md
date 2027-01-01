# 0044 · Keep shared subviews valid through return and drop

> **Current cross-reference.** A9 permits independent shared loans. [A11 scoped reborrowing](0082-span-reborrow.md) adds a parent lifetime and a different return order.

Two callers can hold overlapping views of one immutable slice. Returning one loan must preserve the other's observations. Mutation and drop require all loans to have ended, even when the remaining view is empty or the proposed write is outside it. A returned handle must never identify a future loan on that owner.

## Model

The [Lean model](../../lean/SharedViews.lean) starts with one live owner of an initialized slice, an empty registry and serial zero. A loan records an owner identity and a serial. The registry holds the authoritative [span](../../lean/SliceBounds.lean) for each outstanding loan. Its invariant bounds all live serials below the next one to issue. Serials are mathematical natural numbers.

| Operation | Rule |
| --- | --- |
| Acquire | Require a live owner and `start + count ≤ size`. Register the span under a fresh serial. An empty span at the end is valid. |
| Read | Check owner identity, liveness and registration. Inside the span, read the owner at `start + index`. Outside the span return no value. |
| Release | Remove exactly the selected live serial. Every other loan keeps its original view and bytes. |
| Update | Require a live owner, an empty registry and an in-bounds index. Change that one value and preserve all other positions. |
| Close | Require a live owner and an empty registry. Closed owners refuse further operations. |

`Step` records successful public state changes. A refusal supplies no successor and reads preserve the state. `History` sequences transitions within one owner incarnation. `aliasStable` proves that issuing an additional loan or retiring another serial leaves an existing read unchanged. `blocked` rules out simultaneous shared use and exclusive access. `cannotUseAgain` proves that a returned loan stays unreadable and cannot be returned again after any such history. An owner that is live and free admits a valid write or close.

Only the public transition relation determines the history. Helper constructors are proof definitions. The model assumes unique owner identities for independent allocations and well-scoped handles. The numbers are bookkeeping, never credentials. This model permits arbitrary release order and overlapping spans. It excludes owner replacement, reborrowing from another loan, mutable references held across calls, interior mutability, concurrency, raw pointers and destructor effects. Closing the owner models invalidation, with no allocator claim.

## Native comparison

The [safe Rust implementation](../../profiles/borrow/views.rs) uses a non-copyable wrapper carrying a real shared reference. It checks offset addition before selecting the subslice. Release consumes the wrapper. Mutation requires an exclusive slice. The explicit return discipline is conservative. Rust may end a borrow earlier at its last use. Each diagnostic control keeps a subsequent use where needed.

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Retain the `Shared views` record with the revision and benchmark sample. The [driver](../../tools/shared_views.py) requires exactly the reviewed pair of Rust files, binds the inputs and expected observations by digest and checks three phases.

- `borrow.model` builds the [proofs and controls](../../lean/SharedViewsTests.lean) with the existing transitive axiom allowance of `propext`. Runtime checks include double return, attempted exclusivity with live aliases, serial reuse and reopening a closed owner.
- `borrow.rust` runs the [Rust driver](../../profiles/borrow/corpus.rs) at optimization levels 0 and 3. Lean and Rust must both match the independent Python observations.
- `borrow.controls` requires one valid borrow sequence to compile and four specific diagnostics from the pinned compiler. These are simultaneous mutation (E0502), moving the owner while borrowed (E0505), using a returned wrapper (E0382) and escaping a local owner (E0515). A different error code or primary source location, an unexpected success or a timeout fails the check.

For each owner size from zero through four, vary both start and count pairs and the probe index independently from zero through size plus one. Try both return orders. The 24,400 histories distinguish failed acquisition, valid loans with missing elements and successful reads. They include the surviving view, a subsequent attempted write, the full owner contents and a fresh view. Rust also challenges offset overflow at the maximum host index. See the [adapter regressions](../../tests/test_shared_views.py) for framing and compiler rejection checks.

These experiments trust the model, kernel, test transport, pinned compiler, standard library and host. The proof covers arbitrary sizes and histories at the model boundary. The differential and rejection controls exercise selected Rust behavior. A general proof of Rust lifetime inference, source correspondence and release qualification remain open. No result enters public admission.
