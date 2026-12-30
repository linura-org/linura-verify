# 0034 · Check local components against a reachable call

The [A3 system](0016-component-composition.md) computes distance with two clamped subtractions followed by exact addition. A locally correct component can still be the wrong provider for that last operation. The full build checks this on two [F2 images](0018-call-lowering.md) derived from the same five entries and import revision.

## Change one import

Keep both ordered arguments and all four local implementations fixed. Change the final tail call in the candidate from slot 3 (`credit`) to slot 0 (the selected `adjust` provider). The caller still requires `A3.exactSum`. Run `make check` and inspect the `integration` field of the `A3 replay` record. Expect one result for each combination of `remaining` or `strict` and revision `v1` or `v2`. Both versions adapt to the original clamped subtraction contract `A2.v1`.

| Evidence | Claim | Result |
| --- | --- | --- |
| Candidate local checks | The selected import, both direct callers and credit satisfy their own specifications in this module. | All four hold. Distance remains `INCONCLUSIVE` with these facts alone. |
| Candidate composition | The final provider must refine exact addition on its required domain and yield distance. | Both are `REFUTED` by the checked execution below. |
| Restored import | The exact original image calls credit on the same intermediates. | The original F2 theorem proves distance for every ordered byte pair with no fault or event. |

At external inputs (2, 254), the direct callers yield (0, 252). Their sum fits in one byte. The clamped subtraction returns 0 while the required addition yields 252. This call violates the postcondition of `Refines (totalContract A2.v1) exactSum`. Reversing the external inputs makes both imports return 252, so a successful run on that order alone would miss the defect.

## Why reachability matters

The [failure theorem](../../lean/A3Integration.lean) works with arbitrary components in the A3 byte model. It takes the checked first and second behaviors, the provider contract and its proof, a wiring proof, and a legal call reached through those behaviors with a conflicting outcome. It derives failure of the interface implication, an actual composed observation and negation of the external guarantee. F2 preservation carries the observation and refutation to the rerouted target. A failed proof attempt alone supplies none of these facts.

The [F1 wrapping target](0017-checked-lowering.md) provides the converse control. It fails the full saturating contract at (254, 2). That pair cannot reach the last call in distance because 256 exceeds the proven bound. Wrapping addition refines exact addition on the required domain, and composition with the two checked callers still proves distance. This control uses the F1 execution relation. It makes no claim about a third F2 image.

## Replay boundary

The [worker](../../lean/A3Replay.lean) reconstructs the original A3 and F2 proofs from the selected provider and credit terms. It separately checks `Replay.locals` against the exact rerouted module. `Replay.integration` joins these terms under one provider, revision, ordered source inventory and pair of exact images. Its theorem contains the reachable intermediate values, both outputs, the incompatible edge, the restored universal guarantee and the wrapping control. Both proof inventories use the existing axiom policy.

The [driver](../../tools/a3.py) binds both rendered modules into the dependency graph. It verifies the returned witness, records both artifact references and compares selective replay with a clean check. The worker rejects a local proof alone, the original target proof alone, exchanged images and an attempt to apply the credit refinement to subtraction. The `a3.integration` phase checks a valid comparison and three substitutions of the candidate image covering the original, another provider and another revision. A substitution must hit the expected kernel rejection and publish no output.

This diagnostic experiment retains the A3 and F2 assumptions about input bindings, structured semantics, renderer, proof replay, kernel and host. The changed program is a typed F2 graph. The original source and Rust differential stay fixed. No historical evidence, native binary behavior, deployment decision or release qualification follows from the report.
