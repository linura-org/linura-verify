# 0021 · Lower and compose scalar functions

[F3/v1](../../ROADMAP.md#composing-verified-components) extends checked lowering to the [A5 scalar language](0020-scalar-signatures.md). It covers every accepted signature, including unit, booleans, all fixed-width integers through 128 bits and zero to 32 mixed parameters. It preserves the existing source budgets, acyclic call graph and arithmetic semantics.

## What a caller receives

For each ordered export and every typed input frame, the linked target returns exactly the source result or the same first arithmetic fault. Both observations have an empty event trace. The [artifact theorem](../../lean/F3Artifact.lean) also transports any proved postcondition on the input and result. A type-correct function may still overflow. A caller that requires success needs a separate proof that the source always succeeds on the requested domain.

## Lowering and composition

The [A5 assembler](../../lean/A5.lean) still resolves the operand stack, checks both arms of branches and resolves each callee against earlier entries. Each constructor now builds the source computation and a [typed stack program](../../lean/F3.lean) with a preservation proof. The source computation consumes a frame directly. Target execution consumes a frame and a separate operand stack. Both share [scalar bounds and checked arithmetic](../../lean/A5Scalar.lean), primitive operations and typed slot access.

The proof for each expression quantifies over any stack below its result. This protects the left operand during evaluation of the right operand. A branch pops its condition and runs one arm. A store executes its initializer once, even if the body ignores the resulting slot. Calls evaluate arguments left to right, push an empty argument frame and pair the values into it in reverse stack order. The linked callee sees only that frame and a fresh operand stack. Its proof supplies the result for the caller's next instruction. Each table entry keeps its own target block, including shared providers.

## Image and replay

The image begins with `F3/v1` and a newline, followed by canonical JSON rows and a final newline. Each row retains the qualified name and ordered signature. Its third field contains instructions.

| Tag | Operands | Action |
| --- | --- | --- |
| 0 | Type, sign, magnitude | Push a scalar |
| 1 | Slot | Load a parameter or local |
| 2, 3, 4 | None | Add, subtract or compare greater-than |
| 5, 8, 9 | None | Begin a branch, separate its arms or end it |
| 6 | Earlier index, result type, arity | Invoke a linked block |
| 7 | Type | Store a local |
| 10, 11 | None for 10, type for 11 | Start a frame or prepend a value |
| 12 | None | Return |

The [restricted worker](../../lean/A5Replay.lean) checks the A5 source term and uses it inside a fresh target proof. The kernel checks the complete rendered instruction table against the submitted one. The [codec](../../lean/A5Codec.lean) checks the version and exact canonical encoding outside the kernel. Only the linked typed program executes. An independent image reader, native compiler, linker or loaded image would require another correspondence proof.

## Regression checks

Run `make check`. The [existing corpus](../../tools/a5_checks.py) compares both Lean executions with the same independent formulas and both checked Rust builds. The [additional cases](../../tools/f3.py) exercise every arity, including mixed reversed arguments, competing faults, unused locals, lazy branches and nested calls. These generated programs run only in the two Lean semantics and stay separate from the reviewed Rust artifact.

With the source proof intact, change the callee, argument type, slot, store, branch, operator, literal or export inventory. Each substitution must fail kernel checking. Version and formatting changes must fail decoding. No rejection may publish findings. A source term alone must fail the target goal. The driver records the image identity and checks the staged inputs again.

The Rust front end, normalized source mapping, shared primitives, codec, proof environment and harness remain trusted. Keep the earlier byte passes for their own source and contract proofs. F3 grants no public admission or release authority.
