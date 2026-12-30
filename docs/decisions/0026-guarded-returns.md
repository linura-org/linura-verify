# 0026 · Check early returns and fallthrough

A guard can prevent a fault. In the [reviewed crate](../../profiles/a6/lib.rs), `advance(255, true)` returns 255. Reordering the guards would return 254. Evaluating the final addition before testing the guards would overflow. The A6 profile preserves all three paths and their order.

## Inspect a crate

```sh
python3 -I -B tools/extract.py profiles/a6 --profile a6 --entry linked --diagnostics json
```

[Extraction](../../tools/a6.py) reads source without executing it. The [A4 module rules](0019-rust-extraction.md) and [A5 scalar grammar](0020-scalar-signatures.md) apply. A function may begin with typed immutable locals, followed by up to 32 ordered statements of the form `if test { return value; }`. Finish with a scalar expression or `return value;`. A unit function may use `return;` and omit the final expression. An ordinary final if-expression still needs both arms. Every test must be boolean. Each return and the fallthrough must match the declared result even after an unconditional true guard.

Check all calls, including those in skipped branches and disconnected functions. Each invocation gets its own frame. Returning from a helper resumes its caller. The A5 limits still apply, counting each guard as a conditional for depth and instruction budgets. Local declarations after a guard, returns nested in expressions, mutation, recursion and loops remain outside A6. The default profile and the A5 table format are unchanged.

## Preserve the first outcome

The graph records the original byte span of each guard. Each program row contains the qualified name, A5 signature, ordered steps and fallthrough expression. A step is a triple. Tags 0 through 11 bind the initializer in field two to a new slot of that scalar type and require an empty third field. Tag 12 tests field two and returns field three on success. Each expression is a separate A5 postfix sequence without stores.

Translating directly to nested selections would leave the handling of early exit entirely in the front end. Instead [Lean](../../lean/A6.lean) assembles the steps into typed control flow and defines its execution independently of lowering. A failed initializer, test or selected return stops evaluation immediately. A false test continues in the same frame. The `A6.preserves` theorem proves equality of the guarded evaluator and the lowered scalar computation for every typed frame by induction. [F3](0021-scalar-lowering.md) then carries that result to the linked stack block. Equality distinguishes underflow and overflow.

The [replay worker](../../lean/A6Replay.lean) checks a kernel proof against the consumer's exact table. The theorem covers ordered names and signatures and equality of the source and stack results for each compiled entry. It starts at the decoded A6 table. The Rust front end, guard boundaries, expression segmentation, name resolution and codec remain trusted. No A6 artifact or historical revision is admitted by the A5 image checker. This experiment supplies no native compilation proof or release decision.

## Exercise both paths

Run `make check` with the pinned tools. The [scalar harness](../../tools/a5_checks.py) enumerates 67,074 input tuples across the five reviewed functions. It compares guarded and stack execution with [independent requirements](../../tools/a6_checks.py) and Rust at optimization levels 0 and 3. Rust's checked panic reports a fault. Lean and the reference functions also distinguish its direction. Only the reviewed fixture enters this executable path.

The negative controls reorder guards and drop one while keeping the consumer's expected table fixed. For malformed rows the controls change both tables, so rejection requires more than comparing identities. They challenge guard and return types, missing fallthrough, a local type, an unknown action, a recursive call and a hidden store. The benchmark records `a6.extract`, `a6.corpus` and `a6.replay` separately. None of these measurements decides correctness.
