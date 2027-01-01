# 0069 · Account for owners when buffer construction stops

> **Current cross-reference.** [B3](../../ROADMAP.md#identifier-inventory) tracks which elements reached initialization. B4 accounts for their cleanup on each exit.

A client intends to construct four elements. Slots zero and one hold A and B. Construction of C succeeds, then the client unwinds before handing C to the buffer. D never exists. Releasing B and A in order would satisfy the [buffer's normal cleanup rule](0049-owned-buffer.md) while losing C. The client must release C first. If the third push instead fails at capacity two, C again belongs to the client.

## Model the cut and the exit separately

The [model](../../lean/PartialBuffer.lean) starts with any valid owned buffer, a finite sequence of planned identities, a push budget and a flag selecting the side of the next constructor. A successful push transfers a local owner to the initialized prefix. The client stops on completion, before a constructor, after construction with a pending owner, or on first rejection with the returned owner. A cut occurs between operations. Push and construction themselves are atomic here.

`progress` proves that successful pushes number exactly the minimum of the input length, budget and initially free slots. `prefixOwners` splits planned identities into a constructed prefix and untouched suffix. It relates the physical slots and optional local to all constructed and previously held owners. `everyCut` establishes the slot boundary and ordered exit account for every capacity, including zero.

| Exit | Ordered events | Remaining obligations |
| --- | --- | --- |
| Normal return, including rejection | Drop the pending local if present, then pop and drop the buffer newest first. | None |
| Modeled unwind | Unwind the more recent local before the buffer destructor drains the prefix. | None |
| Abort | No drop events. | The entire live inventory at the cut. |
| Unknown | No account available. | Unresolved |

With distinct identities, `conservation` proves that the concatenated drop log, outstanding inventory and untouched suffix contain every planned and initially held identity exactly once for each available account. The suffix represents constructors that never ran. Abort lists obligations in cleanup order without executing them. `withheld` excludes a completion claim on abort or an unknown exit even when the buffer is empty. The [kernel checks](../../lean/PartialBufferTests.lean) audit these theorems and adverse examples for transitive axioms beyond `propext`.

## Inspect one case

The [independent oracle](../../tools/partial_buffer.py) predicts the occupied length arithmetically and numbers planned tokens starting at one. Use the same consumer-selected cut when inspecting an observation.

```python
from tools.partial_buffer import Cut, UNWIND

cut = Cut(capacity=4, planned=4, attempts=2, stage=True, exit=UNWIND)
row = bytes([2, 3, 1, 2, 1, 2, 1, 3, 3, 2, 1, 0])
assert cut.inspect(row) == "cleaned"
```

The first four bytes give stop reason (complete, before, staged, full, numbered 0 through 3), pending identity or zero, untouched count and occupied length. The occupied IDs follow in physical order. Exit tag 0, 1 or 2 introduces two length-prefixed lists of dropped and outstanding IDs. The row above records slots 1 and 2, an unwind, drops 3, 2, 1 and zero outstanding. Any other requested exit maps to a single 255 marker after the occupied IDs. Inspection returns `abort` or `unknown` for the corresponding observations and rejects mismatched bytes. It cannot authenticate an observation.

## Reproduce the comparison

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Read the `Partial buffer` record. The [shared runner](../../tools/fixed_buffer.py) stages the original [safe owned buffer](../../profiles/ownership/owned.rs) alongside the [guard](../../profiles/cleanup/guard.rs) and [driver](../../profiles/cleanup/corpus.rs) after checking both file inventories. It compares all bytes against independently predicted transcripts. Each phase binds the same sources, toolchain settings, corpus, expected transcript and counts.

- `cleanup.model` builds the Lean proofs and executes the model. The corpus uses capacities 0, 1, 2, 4 and 8, planned lengths through capacity plus three, every budget through the planned length, both interruption points and four exits. Of 1,280 cuts, 632 have a nonempty proper prefix.
- `cleanup.rust` runs unit tests and compares actual normal returns and controlled stack unwinding at optimization levels 0 and 3. A typed `resume_unwind` payload carries the same pre-cleanup state as the return value. The observer catches that payload outside the constructor scope. Every token destructor records its identity and whether the thread is unwinding. The harness requires an unwind build and rejects unrelated panics. Abort and unknown are simulations using `forget`. No process is aborted.
- `cleanup.controls` keeps the same result and slot snapshot. One faulty guard forgets the first issued token. The other drops a second token with its identity before dropping the original. This safely repeats a release identity without double-freeing storage. Each control changes 280 normal and 280 unwind transcripts. The [regressions](../../tests/test_partial_buffer.py) also reject a reordered log and a same-length substitution.

## Assumptions

Assume distinct owner identities, adequate resources, single-threaded execution, successful construction up to the cut and terminating, nonpanicking destructors. Trust the model, kernel, reviewed checkout, observer, pinned tools and host. Rust comparison gives finite observations under the configured unwind strategy. General Rust source correspondence, panics inside constructors or destructors, nested unwinding, unsafe storage, allocator behavior, foreign unwinding and process termination remain outside the experiment. No admission rule, source grammar or release authority changes.
