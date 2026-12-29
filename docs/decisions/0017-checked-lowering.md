# 0017 · Check one compiler pass

[F1/v1](../../ROADMAP.md#composing-verified-components) lowers the checked byte model to a structured stack program. It is an offline experiment in `make check`. It leaves the R0 contract, public interface and qualification policy unchanged.

## What is preserved

Read [the target semantics and theorem](../../lean/F1.lean) together. For any typed R0 function and every byte pair, the source and compiled program have exactly the same observations in both directions. An observation includes the result byte or first arithmetic fault and the event list. In this pure fragment the only trace is empty. Both evaluators terminate by structural recursion given adequate resources.

The target indexes instructions by slot count and input and output stack depths. Operators pop right then left. Both arms must leave the same stack shape and only the selected arm runs. A store extends the slot environment after evaluating its initializer, even when the slot is unused. The proof proceeds in three steps.

1. Induct on expressions. Executing emitted code on any incoming stack either fails with the same fault or pushes one result above the unchanged stack. This protects a left operand during nested right operands.
2. Induct on bodies with an arbitrary environment. Each initializer extends both environments with the same byte. Compose with the existing source-to-model theorem.
3. Transport the complete source guarantee through this equivalence. The [artifact theorem](../../lean/F1Artifact.lean) also requires the exact source and the exact rendering of this target. Its conclusion includes progress and the independent source specification.

## What replay checks

[Replay](../../lean/F1Replay.lean) uses the [A1 inventory](0012-entry-inventory.md) and rechecks the original model terms through the shared source bridge in the restricted worker. It builds each conclusion from the consumer's entry, staged Rust, compiled term and staged F1 text. The kernel checks the composed term, including the equality of the rendered program with that text, and audits its transitive axioms. The stream starts with `F1/v1`, uses one instruction per line and delimits branches with `if.gt`, `else` and `end`. The semantics apply to the typed target. No external reader or interpreter for this text has been verified.

The [driver](../../tools/f1.py) compares all 65,536 ordered inputs per entry against the same corpus already compared with Rust at optimization levels 0 and 3. It records artifact identities, the parent subject, checker, packet and corpus. These diagnostics have no authority outside the run. Replacing just the guarded addition with wrapping addition preserves every output because that branch only runs when the sum fits. Even this edit must fail the exact rendering check without publishing findings. [Regression cases](../../lean/F1Tests.lean) cover evaluation order, unselected arms, a faulting unused initializer and a spurious event.

For the [wrapping example](../../examples/check_design.py), keep the successful source saturation proof and the target's own modulo-256 proof. Evaluate these independent requests for full-domain preservation under the existing disposition rules.

| Evidence for the bridge | Result |
| --- | --- |
| Only the two local proofs | `INCONCLUSIVE` |
| A proof for the original target submitted for the replacement | `INVALID` |
| Checked witness at (254, 2) with source 255 and target 0 | `REFUTED` |

Moving checked addition before its guard gives a second checked counterexample at the same input. The target overflows before it can choose the saturating arm. A failed proof alone never establishes either counterexample.

## Boundaries

Review the source interpretation, target semantics, observation relation, renderer, worker and driver. The kernel and the existing axiom policy remain in force. The pass covers the pure expression and binding grammar. Direct calls, general Rust, resource bounds, rustc, LLVM, linking, loading and machine execution remain outside the theorem. Any subsequent pass must bind this exact target and prove its own observation relation before claiming a longer chain.
