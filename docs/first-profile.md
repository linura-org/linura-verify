# Verifying byte arithmetic

Both examples use the same Rust subset. Addition tests how the implementation handles overflow. Subtraction reveals whether the translation reversed the arguments.

The Rust functions below are examples for the proposed verifier. The [Python script](../examples/check_design.py) checks their arithmetic models and illustrates the [admission rules](admission.md). Formal proofs are planned.

## Saturating addition

A meter stores an unsigned byte. Adding another unsigned byte must saturate at 255. Every input pair must terminate normally. The operation has no external effects and must never overflow, including in a build with overflow checks enabled.

```rust
pub fn credit(used: u8, amount: u8) -> u8 {
    let room: u8 = 255u8 - used;
    if amount > room {
        255u8
    } else {
        used + amount
    }
}
```

The specification uses natural numbers. For every `u, a` in `0..=255`, the sole return value must be `min(255, u + a)`. The sum in this formula is mathematical addition. Translating it as wrapping byte addition would change the requirement.

| Inputs | Expected | Purpose |
| --- | --- | --- |
| 0, 0 | 0 | Lower endpoint |
| 0, 255 | 255 | Exact capacity |
| 254, 1 | 255 | Last valid addition |
| 254, 2 | 255 | First overflow if the guard is removed |
| 255, 0 | 255 | Zero increment at saturation |
| 255, 255 | 255 | Largest mathematical sum |

## Clamped subtraction

Saturating addition is commutative. A translator can accidentally exchange the two inputs and still pass every saturation test. The second example uses `max(0, balance − debit)` over mathematical integers. It checks that the same source correspondence machinery also handles argument order.

```rust
pub fn remaining(balance: u8, debit: u8) -> u8 {
    if debit > balance {
        0u8
    } else {
        balance - debit
    }
}
```

This is a separate source unit. On `(5, 2)` the expected result is 3. Swapping the inputs gives 0. For each pair the guard selects zero exactly when subtraction would underflow. The other path computes the mathematical difference within byte range. The same six obligations apply to both examples. Only the formula for the return value changes. An incorrect binding must fail its structural mapping check even when the function happens to be commutative.

## Model and source claims

**M0 · model.** The subject is a canonical, typed expression tree with one function and two byte parameters. Its evaluator returns a byte or a distinguished arithmetic error. Evaluation is strict left to right. Only the selected conditional branch runs. Structural recursion proves termination. No heap, calls or ambient state exist in this model.

**R0 · Rust source.** The subject is one exact source unit in the approved grammar and configuration, with a checked mapping to M0 and explicit Rust semantic assumptions. A successful M0 proof alone cannot satisfy R0. The first Rust claim ends at source semantics. Binary execution is outside both profiles.

### Rust subset for R0

- Rust 2024, one free public function with two `u8` inputs and a `u8` return, a finite list of immutable annotated byte bindings and a final expression. Fixed-width unsigned decimal literals use the `u8` suffix. Input bytes are ASCII, whitespace is explicit, names are unique and no shadowing is allowed.
- Expressions consist of variables, literals, parentheses, addition, subtraction and conditional expressions. A condition is a strict greater-than comparison of bytes. Both branches return a byte. Checked arithmetic failure is an observable error. R0 requires overflow checks to be enabled. Valid proofs must exclude arithmetic failure on all reachable paths. A wrapping configuration requires a separate interpretation.
- Require a well-typed, complete parse and agreement with the pinned Rust front end. Establish correspondence of name binding, evaluation order, branch selection, widths, arithmetic and return value. Model the entry point from parameter values to return or failure, under adequate execution resources.
- Exclude attributes, macros, hidden modules, external crates, casts, calls, recursion, loops, references, heap, traits, generics, unsafe operations, assembly, foreign calls, build scripts, conditional compilation and generated input. Reject trailing items even if the chosen entry point never calls them.
- Keep the accepted fragment deliberately narrow until the grammar, semantics and mapping are reviewed. A parser accepting extra constructs must return `UNSUPPORTED` for them. A wrong binding or translation is `INVALID`.

## Obligations for the example

| ID | Required statement | Why it matters |
| --- | --- | --- |
| D | Domain is all 65,536 byte pairs. Both branches have witnesses. | Rules out an accidental empty or narrowed domain. |
| T | Evaluation terminates and has exactly one outcome for each admitted input. | Rules out partial correctness by divergence or an empty behavior set. |
| S | The selected path never underflows or overflows. | Rules out errors masked by wrapped arithmetic. |
| F | The returned byte equals the saturation specification for every pair. | A constant 255 is safe but wrong. |
| E | The expression produces no external effects. | Prevents silent effects in future extensions. |
| B | For R0, each admitted input has at least one execution. Every source execution is defined, terminates and maps to the same M0 outcome with matching bindings and observations. | Prevents a proof for an unrelated model from admitting source. |

**Proof outline.** Since `0 ≤ u ≤ 255`, subtraction gives a representable `r = 255 − u`. If `a > r` then `u + a > 255` and the branch returns 255 without executing an overflowing addition. Otherwise `u + a ≤ 255` and byte addition agrees with natural addition. Both paths return the specified value. The expression structure supplies termination and absence of effects. This reasoning still needs formal checking against the exact expression tree.

For D, T, S, F and E require kernel-checked statements, individually or projected from a checked conjunction. D's branch witnesses are specific to this example.

For B require a correspondence theorem replayed by the kernel, tying the exact source bytes and binding map to the model. A verified translation may supply this theorem when its entry point and invocation are checked. Prove nonempty source behavior and rule out divergent, undefined or stuck executions for each admitted input. Otherwise a source model with no executions could satisfy a one-way containment check. Keep the semantics definition and any unverified front-end assumptions visible. Differential agreement with Rust is useful for finding errors and cannot discharge B by itself.

The [claim registry](../contracts/claims.json) assigns these obligations to each function. The [generated inventory](../STATUS.md#planned-claims) lists the direct dependencies. The source profile inherits the model obligations for the same function. A proof of B alone is insufficient.

## Decision walkthrough

1. The consumer selects R0, the source bytes, target configuration and reviewed saturation contract. The plan derives D, T, S, F, E and B.
2. A worker produces a Lean proof about the expression tree. A clean checker reconstructs and replays its statements. With B open, the R0 request remains `INCONCLUSIVE`. A separate M0 request could pass.
3. A checked mapping for these exact bytes closes B. Only if the remaining gates pass may the result state `ACCEPTED · R0 · source`.
4. Changing the guard to `amount > room + 1u8` breaks S at `(0, 0)` because computing the guard overflows. Reusing the prior bundle yields `INVALID` due to a subject mismatch. A fresh, validated witness against the new subject yields `REFUTED`.
5. Asking about the compiled executable requires a different profile and a compilation bridge. Without a supported binary profile return `UNSUPPORTED`. A missing certificate within a supported profile yields `INCONCLUSIVE`.

## Minimum regression set

The executable exercise compares a hand-written Python model against the independent arithmetic specification for every pair. It also checks a wrong constant, wrapping addition, the overflowing guard and the equivalent expression `if room > amount { used + amount } else { 255u8 }`. At equality both expressions give 255. The subtraction example checks each pair again with correct and reversed bindings. An equivalent implementation needs a new subject binding even when it computes the same result.

Decision examples exercise the abstract ordering of findings and all 96 subsets of the five model and six source obligations. Only the complete set in each scope passes when there are no other findings.

A second coverage exercise uses two hypothetical targets, each requiring the six source obligations. Each obligation has four possibilities across two targets, giving 4⁶ = 4,096 subsets. Pooling labels would appear complete in 3⁶ = 729 cases. Only one has all twelve obligations, so the exercise checks that the other 728 cannot pass. These are simulated proof labels.

No Rust parser, kernel, compiler, signature validation or replay service is exercised.
