# 0049 · Follow owned elements through normal buffer cleanup

> **Current cross-reference.** B1 tracks who owns each initialized element. [B3 and B4](0069-partial-buffer.md) extend the analysis to partial construction and exceptional cleanup.

Consider a full buffer holding A. A caller tries to push B. Returning A while keeping B could still produce exactly one destructor call per value. The caller needs a stronger guarantee. A failed push must return B and leave the entire buffer unchanged. Check transfer identity and cleanup separately.

## Ownership contract

The [model](../../lean/OwnedBuffer.lean) specializes the [fixed buffer](0041-fixed-buffer.md) to optional owners. The [safe Rust implementation](../../profiles/ownership/owned.rs) uses an inline array of `Option<T>` and a private length. It imposes no `Copy`, `Clone` or default-value requirement on T. Every slot holds an initialized option. Exactly the slots below the published length hold elements.

`Represents` relates every physical slot to a logical stack with its newest owner first. The first element pushed occupies slot zero. `initial` establishes this relation for every capacity, including zero. `initialized` identifies the occupied prefix.

| Operation | Transfer | Storage after the operation |
| --- | --- | --- |
| Push with space | The buffer owns the argument. | `accepts` extends the stack by one. |
| Push when full | The caller receives the original argument. | `rejects` gives the original buffer exactly. |
| Pop a nonempty buffer | The caller receives the newest owner. | `takes` restores the previous prefix and clears the slot. |
| Pop an empty buffer | No transfer occurs. | `popEmpty` gives the original buffer exactly. |
| Normal scope exit | The buffer releases its remaining owners newest first. | `cleanup` derives the release sequence by repeatedly popping the live prefix. |

The modeled client immediately drops each returned owner. A stop returns from the client before any later arguments are created. On either return or fallthrough the buffer destructor drains the remaining stack. For arbitrary finite scripts and valid initial storage, `conservation` proves that the combined drop log is a permutation of the issued and initially held owners. With a distinct identity per owner, `exactlyOnce` proves that the log has no repeated identity and its membership is exactly that set. Equal payloads may have distinct identities. Clients that keep a returned owner take responsibility for its later disposal.

## Reproduce the comparison

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Keep the `Owned buffer` record with the tested revision. The [shared runner](../../tools/fixed_buffer.py) requires exactly the reviewed Rust files and checks their contents again after execution. Each experiment has its own work directory, source and toolchain identities, corpus digest and expected-output digest.

- `ownership.model` builds the proofs and [Lean controls](../../lean/OwnedBufferTests.lean). The transitive axiom audit allows only `propext`. Kernel examples rule out returning the old owner, omitting a live owner on early exit and destroying a popped owner twice.
- `ownership.rust` runs unit tests and the [Rust client](../../profiles/ownership/corpus.rs) with overflow checks at optimization levels 0 and 3. Each token records its own destructor invocation. The client checks that each operation returns before any destruction, then drops the returned token. Compare the returned identity, length and entire visible prefix after every operation, followed by the exact destructor log.
- `ownership.controls` runs two safe local mutations at both optimization levels. Forgetting the remaining tokens during cleanup changes 532 scripts. Exchanging the incoming and last stored token on failure changes 89. Each result must match the complete, separately predicted faulty output.

The [driver](../../tools/owned_buffer.py) enumerates all scripts of up to five push, pop or stop commands at capacities 0, 1, 2, 4 and 8. Each capacity also receives one longer script that fills, rejects, drains, tries an empty pop and refills before returning. The 1,825 scripts issue 1,540 owners and include 1,510 explicit returns. The [regressions](../../tests/test_owned_buffer.py) check that every observed prefix partitions the issued identities between the buffer and the caller's drop log.

## Limits

Trust the definitions, kernel, reviewed checkout, observation code, toolchains and host. Assume representable arrays, sufficient resources, ordinary single-threaded returns and terminating destructors without panics. The model describes ownership identities and drop events. Rust comparison supplies finite observations. Source correspondence, general destructor effects, unwinding, allocation accounting, unsafe storage and foreign calls remain open. No grammar, admission or release policy changes.
