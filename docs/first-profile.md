# Verifying byte arithmetic

**S0.1 · arithmetic/v1 · design contract, registry revision 2.** The [profile fixtures](../contracts/arithmetic-v1.json) identify the two reference models, branch witnesses and layer coverage. The [decision record](decisions/0002-arithmetic.md) explains the restrictions. This revision defines the statements to prove. It confers no admission or qualification.

Both examples use the same Rust subset. Addition tests how the implementation handles overflow. Subtraction reveals whether the translation reversed the arguments.

The Rust functions below illustrate the experimental M0 model and R0 source profile. In `credit.M0.D` the final letter identifies the domain obligation. In `credit.R0.B` it identifies the source bridge. The [roadmap](../ROADMAP.md#identifier-inventory) uses the same letters for separate tracks. The [Python script](../examples/check_design.py) checks their arithmetic models and illustrates the [admission rules](admission.md). Lean checks the [model proofs](#lean-model-proofs). The [source experiment](decisions/0006-source-correspondence.md) checks the two exact source units under the R0 interpretation.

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

This is a separate source unit. On `(5, 2)` the expected result is 3. Swapping the inputs gives 0. For each pair the guard selects zero exactly when subtraction would underflow. The other path computes the mathematical difference within byte range. The same six obligation kinds apply independently to each function, with its own bindings, branch witnesses and result formula. An incorrect binding must fail its structural mapping check even when the function happens to be commutative.

## Model and source claims

An M0 request names a finite expression tree and one of the two mathematical contracts. An R0 request also names the exact source bytes, the function, the Rust configuration and its mapping to M0. A model decision cannot authorize source code. Neither profile covers a binary.

### M0 evaluation

Let `U = {0, …, 255}`. A model contains exactly two positional parameters, an ordered sequence of immutable bindings and a final expression. Slots 0 and 1 hold the inputs. Binding `i`, numbered from zero, initializes slot `2 + i`. Only earlier slots are visible in its initializer. All slots and expressions have byte type. Names in the fixtures record the source correspondence.

| Expression | Static checks | Evaluation |
| --- | --- | --- |
| `byte(n)` | Integer in U | Return n. |
| `slot(i)` | Nonnegative integer below the current slot count | Return slot i. |
| `add(a,b)` | Two byte expressions | Compute their mathematical sum. Signal overflow above 255. |
| `sub(a,b)` | Two byte expressions | Compute their mathematical difference. Signal underflow below 0. |
| `if_gt(a,b,t,f)` | Four byte expressions | Compare the first two values as unsigned bytes. Evaluate t if the first exceeds the second, otherwise f. |

Check the full tree, including both conditional branches, before evaluation. Reject cycles, wrong arity, unknown constructors, invalid slots and malformed literals. The fixture notation uses tagged arrays. For example, `["slot", 0]` denotes the first parameter. Boolean and floating-point JSON values cannot stand for integers. Parameters and bindings are ordered JSON arrays. Each binding pairs a name with its initializer. A witness is an array of two byte inputs and the expected byte output for the named branch of the final conditional. These are development fixtures, separate from the future evidence encoding.

Evaluate bindings in order, including unused ones. Evaluate operands from left to right. The first arithmetic failure ends evaluation immediately. The model has three possible outcomes per evaluation, `return(n)`, `overflow` or `underflow`. The latter two represent the direction of an arithmetic error. Execution produces no external events. Ill-formed trees have no evaluation judgment. Resource exhaustion in a tool leaves a check incomplete and is never an M0 outcome.

For example, `(255 + 1) - 1` signals overflow even though the mathematical result fits. In `credit(254, 2)` the unselected sum would overflow, but execution returns 255. These cases distinguish eager operand evaluation from branch selection.

### Executable M0 semantics

The [Lean model](../lean/M0.lean) represents bytes as `Fin 256` and visible slots as `Fin n`. An `Expr n` can refer only to one of the `n` slots in scope. A binding in `Body n` computes its initializer with those slots and continues in `Body (n + 1)`. The lemmas `extend_old` and `extend_new` show where earlier values and the new value can be read.

A `Program` starts in `Body 2`. The two arguments of `run` range over all bytes. There is no parameter for a caller to supply a smaller domain. Structural recursion gives every well-typed tree a result. The result type separates a returned byte from overflow and underflow. The lemmas `add_spec` and `sub_spec` relate the primitive results to natural-number arithmetic. In particular, a successful subtraction must give a value that adds back to the original minuend.

The guard and binding lemmas work for arbitrary subexpressions. Once both operands return, `Expr.eval_ifGt_ok` reduces the conditional to its selected arm. `Body.eval_bind_ok` evaluates the rest with the new value in scope. `Body.eval_bind_error` propagates the initializer's fault regardless of what follows.

The [fixture adapter](../lean/ModelFixtures.lean) checks the inventory and both arms of every conditional. Its depth limit is 128 nodes per expression path, including the leaf. This limit applies after JSON parsing. The typed evaluator uses no fuel. [Python](../tests/test_arithmetic.py) checks Rust names, witnesses and layer declarations. The build rejects duplicate keys and non-integer number tokens before Lean reads the staged file. These checks apply to development fixtures only.

The [closed examples](../lean/M0Tests.lean) exercise evaluation order and scope. The [adapter tests](../lean/FixtureTests.lean) include a program whose arms differ at equality. Changing `>` to `>=` would pass both reference examples at every input but fail this test. The [corpus](../lean/Corpus.lean) compares each validated program to its [natural-number formula](../lean/Arithmetic.lean) before emitting bytes for comparison with Rust and Python.

### R0 grammar

The input is one ASCII Rust 2024 library source unit. The selected function name must match the contract. The grammar consumes the entire file. Quoted strings are literal tokens. Braces outside quotes denote repetition.

```ebnf
unit    = "pub" "fn" name "(" param "," param ")" "->" "u8"
          "{" { binding } expr "}" EOF ;
param   = name ":" "u8" ;
binding = "let" name ":" "u8" "=" expr ";" ;
expr    = sum | "if" sum ">" sum "{" expr "}" "else" "{" expr "}" ;
sum     = atom { ( "+" | "-" ) atom } ;
atom    = name | literal | "(" expr ")" ;
```

- Scan maximal words. A name matches `[a-z][a-z0-9_]*` excluding `u8` and all Rust 2024 [strict and reserved keywords](https://doc.rust-lang.org/reference/keywords.html). A literal is a single word matching `(0|[1-9][0-9]{0,2})u8` with value at most 255. A word is a maximal run of ASCII letters, digits or underscores. Adjacent words require whitespace. The arrow is one contiguous token.
- The only whitespace is space, horizontal tab, LF or CRLF, allowed between tokens and at file boundaries. Reject a byte order mark, comments, attributes, directives, trailing items and alternate literal forms. There is no implicit preprocessing.
- Function, parameter and binding names must be distinct. Resolve each use to an earlier parameter or binding. Reject shadowing, unbound names and forward references, including in a branch that never executes.
- Fold `+` and `-` left to right at the same precedence. Parentheses group expressions. A conditional used as an arithmetic operand must be parenthesized. The guard is a strict unsigned comparison. There are no calls, mutable assignments, macros, casts, loops, references, unsafe operations, foreign functions or ambient state.
- Require Rust 2024, `-C overflow-checks=yes`, the recorded target, a pinned front end and a successful type check of the whole unit under the declared settings. Build scripts, generated input and external crates are outside R0. No executable, layout or timing guarantees follow from this choice.

The [Rust Reference on operands](https://doc.rust-lang.org/reference/expressions.html), [arithmetic overflow](https://doc.rust-lang.org/reference/expressions/operator-expr.html) and [branch selection](https://doc.rust-lang.org/reference/expressions/if-expr.html) provides the language context. This grammar intentionally admits only a subset. A syntactically eligible unit must still agree with the pinned front end.

### Source correspondence

Bind the exact file before removing whitespace or parentheses. Preserve the ordered parameter names and assign a slot to each declaration. Translate literals, variable uses, addition, subtraction and conditionals to the five constructors above. Record the byte span of each declaration and use, with zero-based offsets and the end excluded. Check that each use maps to the correct declaration. No operand exchange, folding, dead-code elimination or branch reordering is permitted in this mapping.

Grouping matters for checked arithmetic. With `x = 5`, the model evaluates `x - (7u8 - 3u8)` to 1, while `(x - 7u8) - 3u8` underflows on the first subtraction. Removing parentheses from the source representation must preserve the operation tree.

The source observation consists of completion, return value or checked arithmetic failure, and external events. Normalize an arithmetic panic at the originating operation to the corresponding M0 arithmetic failure for comparison. S rules out either failure on every admitted input. Other panics, divergent or stuck executions and undefined behavior cannot be hidden by the projection.

| Case | Required treatment |
| --- | --- |
| Valid Rust using `>=`, a shadowing `let`, an extra function, a macro or wrapping configuration | `UNSUPPORTED` for R0. |
| Malformed syntax, duplicate parameter names, unbound variable or invalid byte value | `INVALID` input. |
| Correct output on all samples but a different binding map in the submitted evidence | `INVALID` correspondence evidence. |
| Missing correspondence proof or an exhausted search budget | `INCONCLUSIVE` if no higher-priority finding applies. |
| Independently confirmed overflow at an admitted input | `REFUTED` for the safety claim of that subject. |

Follow the [decision precedence](admission.md#3-decision-procedure) for mixed findings. A valid Rust feature outside this grammar is outside the profile even if it could be rewritten into the fragment.

### Layer coverage

The [architecture](../ARCHITECTURE.md#verification-layers) defines the layers. For both examples, `required` creates proof obligations, `excluded` requires a checked feature exclusion, `assumed` is an explicit premise, and `outside` makes no claim about that layer.

| Layer | Treatment | Basis |
| --- | --- | --- |
| L1 | required | M0 typing and evaluation. R0 additionally requires the complete source mapping. |
| L2 | excluded | Byte values only. No references, allocations or pointer operations. |
| L3 | excluded | No unsafe blocks, raw pointers or FFI. |
| L4 | required | The individual contracts below cover all byte pairs. |
| L5 | excluded | No concurrency, shared variables or asynchronous effects. |
| L6 | assumed | Sufficient execution resources for the Rust function. No stack, time or allocation budget is proved. |
| L7 | excluded | No durable state, protocol, transaction or recovery. |
| L8 | outside | No claim about compiler transformations. |
| L9 | outside | No executable or linkage claim. |
| L10 | outside | No claim about deployed hardware, drivers or operating systems. |

The [trust register](../STATUS.md#assumptions-to-audit) names the reviewed model, proof kernel, checking host, source interpretation and execution resource premise. M0 evaluation is mathematical. The execution resource premise applies to R0. Both profiles rely on a functioning replay host. The source mapping itself must be proved even when the front-end interpretation is trusted.

## Obligations for the example

| ID | Required statement | Why it matters |
| --- | --- | --- |
| D | The admitted domain equals U × U. Witness both outcomes of the reference function's final guard. | Rules out an accidental empty or narrowed domain. |
| T | Evaluation terminates and has exactly one outcome for each admitted input. | Rules out partial correctness by divergence or an empty behavior set. |
| S | The selected path never underflows or overflows. | Rules out errors masked by wrapped arithmetic. |
| F | Every pair returns the specified byte. For credit use min(255, u + a). For remaining use max(0, balance − debit). | A constant 255 is safe but wrong. |
| E | The expression produces no external effects. | Prevents silent effects in future extensions. |
| B | For R0, each admitted input has at least one execution. Every source execution is defined, terminates and maps to the same M0 outcome with matching bindings and observations. | Prevents a proof for an unrelated model from admitting source. |

Derive D, T, S, F and E independently for each model. The result for `credit` cannot discharge an obligation for `remaining`. R0 inherits all five and adds B. The [registry](../contracts/claims.json) gives the direct dependencies. The [source decision experiment](decisions/0007-source-decisions.md) also checks consumer-selected equations against F. Every root remains mandatory even when one proof covers several statements.

- D fixes the input domain. T, S and E each use D.
- F requires T and S so a returned value covers every pair, with no missing executions or arithmetic failures.
- B uses D and T to establish which source executions and model outcomes to compare. R0 still requires S, F and E independently. A faithful translation can preserve a bug.

Changing these dependencies requires review of the contract. Regenerating a status page cannot authorize a weaker set.

**Saturating addition.** Since `0 ≤ u ≤ 255`, subtraction gives a representable `r = 255 − u`. If `a > r` then `u + a > 255` and the branch returns 255 without executing an overflowing addition. Otherwise `u + a ≤ 255` and byte addition agrees with natural addition. Both paths return the specified value. The expression structure supplies termination and absence of effects.

**Clamped subtraction.** If the debit exceeds the balance, the guard returns zero before evaluating the difference. Otherwise the difference lies between zero and the original balance, inclusive. Each branch therefore agrees with the contract and avoids underflow.

D, T, S, F and E require kernel-checked statements, individually or projected from a checked conjunction. The witnesses for D establish reachability only. The domain and all universal statements still range over U × U.

For B require a correspondence theorem replayed by the kernel, tying the exact source bytes and binding map to the model. A verified translation may supply this theorem when its entry point and invocation are checked. Prove nonempty source behavior and rule out divergent, undefined or stuck executions for each admitted input. Otherwise a source model with no executions could satisfy a one-way containment check. Keep the semantics definition and any unverified front-end assumptions visible. Differential agreement with Rust is useful for finding errors and cannot discharge B by itself.

## Lean model proofs

The [proofs](../lean/ArithmeticProofs.lean) use the [closed M0 programs](../lean/ArithmeticModels.lean) and the existing [natural-number specifications](../lean/Arithmetic.lean). The declarations `Fixtures.creditClaims` and `Fixtures.remainingClaims` each establish one [record of five properties](../lean/M0Claims.lean). No JSON parser, file access or enumeration of input pairs enters the proofs.

| Field | What Lean checks |
| --- | --- |
| D · `domain` | Both inputs range independently over all 256 bytes. Each named witness checks the original return value and the branch taken. A second run replaces only the final arms with distinct markers to distinguish equal outputs. |
| T · `total` | Structural recursion supplies an outcome for every pair. Two outcomes of the same application of `run` must be equal. This also holds when evaluation returns a fault. |
| S · `safe` | Every input returns a byte, so neither fault can occur. |
| F · `functional` | The proof splits on the actual guard. On each path the returned byte equals the mathematical specification. The same successful-return proof supplies S. |
| E · `effectFree` | A shared induction over the M0 constructors covers every initializer, operand and arm. The effect claim relies on the reviewed semantics of those constructors. |

Each theorem names its program, specification and two branch witnesses. Before running the corpus, the [fixture loader](../lean/ModelFixtures.lean) compares the decoded tree and both witness triples with the values used in the theorem. Python independently checks the branch and result of each witness. A deliberate change of examples must update the fixture and the Lean witnesses together.

Output equality alone can miss structural errors. Swapping the operands of the final sum in `credit` preserves every result but changes the tree. The inputs (254, 2) and (254, 1) both return 255 but take opposite arms. Lean proves that swapping their branch labels violates D. It also proves that applying the credit formula to `remaining` fails at (5, 2). The source check adds a separate bridge for each unit.

The counterexample `Fixtures.badGuard_overflows` changes only the credit guard to compare against `room + 1`. At (0, 0) the guard tries to compute 256. The resulting overflow directly refutes `Safe` for that program. The original model and contract are unchanged.

A clean `make check` recompiles the proofs. With Lean 4.37.1, `#print axioms` reports only propositional extensionality (`propext`) for both claim records and the safety refutation. The [replay experiment](engineering.md#offline-model-replay) reconstructs the goals and checks the axiom dependencies again in a fresh environment. The [registry](../contracts/claims.json) continues to record design obligations only.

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

The [fixture tests](../tests/test_arithmetic.py) interpret both model trees and compare them against the two Python functions for every input pair. They also reconstruct the two reference listings from the fixtures and compare the resulting text with the code blocks above. This comparison uses normalized line endings. A future R0 check must bind the original file bytes, including line endings. This guards against drift in the examples. It cannot establish B for arbitrary Rust source.

The [offline build](engineering.md#offline-build) also checks the exact bytes of [credit.rs](../crates/arithmetic-fixtures/src/credit.rs) and [remaining.rs](../crates/arithmetic-fixtures/src/remaining.rs) against those reconstructed listings. It compiles the two functions and compares their output with the Python examples and the [Lean formulas](../lean/Arithmetic.lean). The [R0 consumer](../lean/SourceReplay.lean) checks the source bridge and M0 obligations together for each of the two files. Use `make verify-source` for both files and `make verify` for M0 only.
