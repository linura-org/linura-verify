# 0018 · Lower direct calls and component graphs

[F2/v1](../../ROADMAP.md#composing-verified-components) extends the [first compiler pass](0017-checked-lowering.md) to ordered modules of binary byte functions. Run `make check` to exercise the pass and the existing source checks together.

## Rule for any well-typed table

The [compiler and semantics](../../lean/F2.lean) use a table in dependency order. An entry is either an arithmetic function or a sequence of direct calls ending in a tail call. A callee index ranges over earlier entries only. Argument indices range over the two incoming bytes and the results already bound in that frame. Indices may repeat. Sharing a provider requires only one table entry.

The compiler lowers arithmetic leaves with F1. Each call pushes the left argument then the right argument using F1 instructions. The target passes the two values to a fresh callee frame. On success a non-tail call appends one result to the caller's slots. A tail call returns the outcome directly. An error stops the sequence.

The proof relates this machine to [A3 sequencing](../../lean/A3Composition.lean). First show that a machine bind implements both the success and fault cases of the source relation. Induction on the body then handles any number of local results. Induction on the table preserves the observations of every export on all byte pairs. The trace remains empty for the pure fragment. Execution assumes adequate resources.

## Checked instance

The [reviewed module](../../lean/F2Artifact.lean) uses the selected provider at index 0, the two direct callers at 1 and 2, credit at 3 and distance at 4. The [existing worker](../../lean/A3Replay.lean) reuses the actual checked import, caller terms and closed system proof. It checks the complete table, exact rendering, selected contract and all three caller guarantees in one additional kernel goal. Swapping the two differences can preserve the final sum while breaking both caller guarantees.

The image contains a version, provider and contract revision followed by ordered leaf and caller instructions. The [driver](../../tools/f2.py) binds the exact image into the existing dependency graph and compares selective and clean replay for both providers and both revisions. Each provider has one executable table shared by the two revisions. Compare all three exports on 65,536 input pairs each against the same reference bytes used by the Rust checks at optimization levels 0 and 3.

## Review checks

- Duplicate a callee, reverse final arguments, change a tail call's slots, substitute a provider or change the revision. Each mutation must fail the image equality check and leave both worker outputs empty.
- Omit the image proof, submit a source proof alone or exchange the caller proofs. None can discharge the target goal.
- Exercise [repeated slots, faults and frame isolation](../../lean/F2Tests.lean) and [artifact invalidation, scope and corpus order](../../tests/test_f2.py).

The general table theorem and the reviewed Rust instance have different scopes. Rust extraction still covers only the A2 and A3 shapes. Review the table semantics, graph binding, renderer and driver together. No new worker privileges or allowed axioms are needed. The typed intermediate program is the execution model. The pass makes no claim about parsing external images, recursion, dynamic dispatch, arbitrary signatures, rustc, native linking, resource bounds or release qualification.
