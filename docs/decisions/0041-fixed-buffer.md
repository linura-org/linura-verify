# 0041 · Preserve an initialized buffer on failed pushes

> **Current cross-reference.** [B2](../../ROADMAP.md#identifier-inventory) covers this safe interface. The [D5 allocation experiment](0060-buffer-allocation.md) observes the allocator separately. B8 addresses unsafe implementation correspondence.

A one-byte buffer containing 42 must still contain 42 after rejecting 99. Returning the rejected byte while overwriting the old one would preserve the length and violate the caller's guarantee. The [safe Rust fixture](../../profiles/buffer/fixed.rs) and [Lean model](../../lean/FixedBuffer.lean) expose the same operations on a fixed-capacity buffer.

## Contract

The model admits any natural capacity, including zero, and any element type with an initial fill value. Storage supplies an initialized value at every index below capacity. A proof bounds the published length by capacity. Only the published prefix is visible to a reader. The Rust implementation uses an inline zero-filled byte array with a const-generic capacity and a private length. Its constructor needs a representable array and sufficient storage.

| Operation | Required outcome | Abstract work |
| --- | --- | --- |
| Read inside the published prefix | Return the value at that position. | One check and one fetch. |
| Read outside the prefix | Return no value, even if the slot physically exists. | One check. |
| Push with space | Write at the old length and publish the next length. Preserve all earlier reads and all other slots. | One check, one store and one publication. |
| Push when full | Return the supplied value and the entire original buffer. | One check. |

The [indexing theorem](../../lean/FixedBuffer.lean) relates each read to the same `SliceBounds.Slice` interface used by the [binary parser](0030-length-field.md). For example, a buffer with capacity four containing `02 00 2a` gives a short payload. Its unused fourth slot cannot complete the field. Pushing 99 makes the two-byte payload available. The parser contract and seven-step bound apply to the visible prefix at any size.

`checkedPush` proves the success or unchanged failure alternative. On success the new slot carries a proof that its index fits, so the increment remains within capacity. The work bound counts the model's operation trace. For any sequence of attempted pushes, `growth` gives the minimum of capacity and the original size plus the number of attempts. `work` bounds total work by three times the number of attempts. `fullSequence` proves that any sequence starting at capacity leaves the buffer intact and charges one check per attempt. These bounds exclude initialization, test output and the execution cost of Lean's functional storage representation.

## Reproduce the checks

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Retain the `Fixed buffer` record with the revision and benchmark samples. The [driver](../../tools/fixed_buffer.py) requires exactly the two reviewed Rust source files, rejects redirects and binds the model, sources, driver, configuration, input corpus and reference output by digest.

- `buffer.model` builds the proofs and [Lean controls](../../lean/FixedBufferTests.lean). The transitive axiom audit allows only `propext`. The controls rule out reading spare storage, publishing a stale byte before writing the new value and overwriting a full buffer on failure.
- `buffer.rust` runs unit tests and the [differential driver](../../profiles/buffer/corpus.rs) with checked arithmetic at optimization levels 0 and 3. Every rejected push also checks that the inline storage has the same base address and length.
- [`buffer.correspondence`](0111-fixed-buffer-program.md) checks the projected Rust method bodies against the model for any valid byte-buffer state. Extraction and the Rust interpretation remain trusted.
- `buffer.controls` runs two deliberate faults at both optimization levels. Exposing initialized spare bytes changes 773 trial transcripts. Overwriting the last byte while returning failure changes 772. The entire output of each variant must match its own independently predicted transcript.

The corpus covers capacities 0, 1, 2, 7, 31, 32 and 257. Its 1,030 trials contain 4,939 push attempts, including 2,055 rejections. Every byte value is both accepted and rejected somewhere in the corpus. Before the first attempt and after every push, compare the complete public prefix, length and read results at the last index (zero when empty), the current length, capacity and 65,535. Rust additionally checks the maximum host index. Each push reports success or the rejected byte. The [adapter tests](../../tests/test_fixed_buffer.py) check framing, counts, mutation sites, measured scope and fixture isolation.

## Limits

Trust the definitions, kernel, toolchains, test framing, reviewed source and host. The proof covers the model. The Rust observations exercise finite cases and leave a general source correspondence proof open. Stable backing addresses give evidence about this array only. They do not measure temporary allocations or prove physical memory or latency bounds. The [owned buffer](0049-owned-buffer.md) checks transfer and normal destruction separately. Allocation accounting, partial initialization, unwinding and an unsafe implementation remain future work. No test report supplies admission or release evidence.
