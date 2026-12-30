# 0020 · Check scalar signatures

[A5/v1](../../ROADMAP.md#composing-verified-components) is an opt-in extension of [A4 source extraction](0019-rust-extraction.md). The default inspector, byte compiler and public verification interface retain their existing scopes.

The [paired comparison](0048-scalar-pairs.md) checks the A5 table separately from its A6 counterpart on equivalent Rust fixtures.

## Inspect a typed crate

```sh
python3 -I -B tools/extract.py profiles/a5 --profile a5 --entry advance --entry minimum
```

The inspector reads a dedicated source directory without building it. It retains A4's roots, file inventory, source spans, module lookup, dependency order and cycle checks. Each function also records its ordered parameter types, result, explicit annotation spans and local types. Inspect [the example](../../profiles/a5/lib.rs) alongside the output.

The grammar admits zero to 32 parameters, one result, immutable annotated locals and direct calls. Scalars are unit `()`, `bool` and the signed and unsigned fixed-width integers of 8, 16, 32, 64 and 128 bits. Omitting the return annotation means unit. Integer literals require canonical decimal digits and an explicit suffix. Negative literals require a signed suffix. There is no implicit widening, narrowing or change of signedness.

Addition, subtraction and greater-than take two integers of one type. Comparisons produce booleans. A conditional requires a boolean and equally typed arms. Check both arms even if a constant guard makes one unreachable. Evaluate only the selected arm. Evaluate operands, call arguments and local initializers in source order, stopping on the first fault. Nested calls may occur in expressions. A5 limits expression depth to 64 and a function to 512 instructions, with the existing limit of 64 call sites. The inherited call parser also bounds call depth at 32.

## Replay contract

The [extractor](../../tools/a5.py) emits rows of qualified name, signature and postfix operations. Signature order is result followed by parameters. Tags 0 and 1 are unit and boolean. The following pairs denote unsigned then signed integers in increasing width. Literal fields hold type, sign and magnitude. Locals extend the front of the frame. Parameters retain their original order behind them. Each call refers to an earlier function index.

The [Lean checker](../../lean/A5.lean) reconstructs typed computations. It requires the exact stack shape at each store and return. Argument packing consumes the callee's ordered signature, including zero arguments. The checker defers execution so that building a branch cannot trigger an arithmetic fault.

The [restricted worker](../../lean/A5Replay.lean) reconstructs a kernel goal for the consumer's expected program. A successful proof supplies a complete table with the same ordered signatures. For all typed frames, a successful return lies within its result type. The arithmetic lemma shows that checking a mathematical integer yields its exact value or the corresponding upper or lower bound violation. This allows functions that can fault. Functional correctness and absence of faults need separate proofs.

The [driver](../../tools/a5_checks.py) rejects a changed but well-typed body against the original goal. It separately changes both the expected and submitted tables for malformed examples, so identity checking alone cannot pass the negative tests. The reviewed build compares Lean and Rust at optimization levels 0 and 3 with independent formulas. Lean distinguishes overflow from underflow. Rust runs with overflow checks and reports a caught panic as a fault. The Rust comparison alone does not classify the panic.

The grid exhausts every domain of at most 131,072 tuples. Larger domains use deterministic Cartesian products of boundary values, adjacent values and representable values around zero. The report lists exhaustive functions separately. Timings are diagnostics under the existing benchmark policy.

## Trust and scope

The Rust front end, resolver, instruction emission, type tag mapping and test harness remain trusted. Kernel checks begin at the normalized program. The prior F2 lowering theorem remains scoped to byte tables. A5 adds a typed interpreter and makes no claim about native compilation or release qualification. Pointer-sized integers, casts, floats, tuples beyond unit, references, ownership, loops, generics, recursion and dynamic dispatch require further profiles.

[F3](0021-scalar-lowering.md) extends the assembler with a separate preservation proof for a typed intermediate target. The source inspector retains its existing scope.
