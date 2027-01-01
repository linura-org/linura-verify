# 0078 · Validate a by-value C interface to a fixed Rust buffer

> **Current cross-reference.** [B6](../../ROADMAP.md#identifier-inventory) identifies the foreign interface. B7 checks the by-value ABI contract against the [B2 buffer](0041-fixed-buffer.md).

## Decision

Exercise one Linux x86-64 GNU calling convention with an independently compiled [C caller](../../profiles/buffer_abi/caller.c) and [Rust export](../../profiles/buffer_abi/export.rs). The [adapter](../../profiles/buffer_abi/contract.rs) uses the existing safe [buffer](../../profiles/buffer/fixed.rs) with capacity two. Keep this experiment outside the R0 grammar and the public replay interfaces.

The symbol `linura_verify_buffer_v1` accepts a frame by value followed by two unsigned bytes in order, operation and operand. It returns a reply by value. Both aggregates have alignment one and no padding. C static assertions and Rust constant assertions fix every size and offset.

| Aggregate | Offsets | Size |
| --- | --- | --- |
| Frame | Length at 0, first and second byte at 1 and 2 | 3 bytes |
| Reply | Status at 0, result byte at 1, frame at 2 | 5 bytes |

Every bit pattern is a valid representation. The operation and length are integers, with validity checked before use. The adapter copies the published prefix into a local buffer using checked pushes. Caller-supplied spare bytes are ignored. Reply slots outside the resulting prefix are zero.

| Condition, in priority order | Status | Result byte | Returned frame |
| --- | --- | --- | --- |
| Length above 2 | 4 | 0 | All zeros |
| Unknown operation above 1 | 5 | 0 | All zeros |
| Read (0), operand below length | 0 | Indexed byte | Existing prefix |
| Read outside prefix | 1 | 0 | Existing prefix |
| Push (1), length below 2 | 2 | 0 | Prefix followed by operand |
| Push when full | 3 | Rejected operand | Original full frame |

No pointers, references, callbacks or ownership transfers cross this interface. The local buffer has inline storage. The host runtime and test output may allocate. No allocation bound follows. The sole unsafe attribute reserves the unmangled Rust 2024 export name in a closed test image. Its safety requires a unique definition of this symbol and the reviewed matching declaration. The operation and buffer forbid unsafe Rust. Compile for abort on panic, with checked overflow. An abnormal exit fails the run. There is no unwind contract across the boundary.

## Proof and measurements

The [Lean model](../../lean/BufferAbi.lean) starts at the decoded fields. `contract` proves that reconstruction, execution and projection through [FixedBuffer](0041-fixed-buffer.md) equal the direct field specification for every input, including widened natural lengths and operation codes. `encodable` bounds all returned statuses and lengths and proves the spare-byte rule. `hiddenSpare`, `fullPreserved` and `invalidLength` make the specific boundary cases explicit. The [driver](../../lean/BufferAbiTests.lean) audits these results under the existing `propext` allowance.

Run `make check` after provisioning the [pinned tools](../engineering.md#dependency-inventory). The [comparison](../../tools/buffer_abi.py) checks the bundled Clang and LLD executables by digest without a system compiler fallback. It builds separate C17 objects and Rust 2024 static libraries for optimization levels 0 and 3, then links each pair in a fresh directory. Compare every input echo and every result field with the independently specified Python transcript. Lean also evaluates the same normal corpus. Each stream has 4,352 ten-byte records covering 4,346 distinct tuples. All byte values occur as accepted and rejected pushes. Both malformed length and unknown tag are exercised together.

Keep the `abi.model`, `abi.calls` and `abi.controls` samples together. Swapping the two same-typed byte arguments at the call site changes 2,310 records. Dropping the rejected operand in the Rust reply changes 256. Require the exact predicted output for each mutant at both optimization levels. A third mutation reverses the reply fields and must fail both C offset assertions in a syntax-only check. Never link or execute mismatched declarations. [Design tests](../../tests/test_buffer_abi.py) pin the six status counts, failure reasons, source inventory and measurement scope.

The formal claim ends at the modeled fields. The finite linked runs rely on both compilers, the linker, host startup objects, GNU runtime libraries, operating system, harness and reviewed source. They leave general source correspondence, compiler correctness, other targets and loaded-image identity open. No unreviewed foreign code enters replay and no observation grants admission. Driver changes affect checker identity. Follow [policy migration](0010-local-trust.md#migration-and-evaluation) when relying on a previously approved checker.
