# 0058 · Compose contracts across ordered calls

The [A3 distance example](0016-component-composition.md) has two direct callers and one selected final import. A larger table can reuse the output of one caller inside another. Even if every leaf satisfies its own specification, a provider change inside an intermediate export can invalidate a caller several edges away.

## Rule for acyclic tables

Use the existing [F2 semantics](0018-call-lowering.md). Every callee index refers to an earlier entry. A call may return to the next instruction in an extended local frame or return directly to its caller. The [relay rule](../../lean/Relay.lean) adds one contract per slot and checks the following obligations.

- Each leaf satisfies its local contract with progress. A new caller establishes its wiring on every legal input.
- For each call the selected provider must refine the required contract. The current frame establishes the precondition. A tail call must meet the caller's postcondition for every permitted result and event trace.
- For a returning call each successful outcome extends the frame and leaves an obligation for the continuation. Its trace follows the provider's events in order. A fault skips the continuation and must still satisfy the current postcondition.

`routed` proves existence of an execution and conformance of every observation by induction over calls. `Linked.source` lifts this result to any ordered F2 table by induction over exports. `Linked.target` transports progress, outcomes and traces to each compiled entry with F2 preservation. No induction hypothesis concerns the current or a later slot. The rule covers arbitrary table sizes under the existing pure byte calling convention. It does not cover recursion.

## Checked relay

The [six-slot example](../../lean/RelayGraph.lean) computes the difference between the maximum and minimum of two bytes. Its first three slots are the existing `remaining`, `strict` and `credit` providers. The first two implement clamped subtraction. Write `d = max(x − y, 0)`.

| Slot | Original wiring | Intended result |
| --- | --- | --- |
| 3 | Apply strict subtraction to `x` and `d` | Minimum |
| 4 | Apply credit to `y` and `d` | Maximum |
| 5 | Pass slots 4 and 3 to remaining | Absolute difference |

The bound `y + d ≤ 255` makes saturating credit meet the exact-addition requirement. Switching only the final subtraction to strict preserves the full external behavior. Both the source and compiled systems must return the mathematical distance on every ordered byte pair with no fault or event. The two rendered modules remain distinct.

Now keep the original final import and replace credit inside slot 4 with strict. All providers still meet their own contracts. The modified callers satisfy the altered formulas for every input. At (8, 5), `d` is 3 and the minimum is 5. The call (5, 3) is legal for exact addition. Strict subtraction returns 2 where 8 is required. The unchanged final subtraction returns 0 instead of 3. The proof establishes the failed refinement, the intermediate observation, the downstream refutation on both source and target and the restored observations. At (5, 8), both versions return 3.

## Replay and trust

During `make check`, inspect `Relay contracts`. The [restricted worker](../../lean/RelayReplay.lean) replays the original A1 and A2 terms for all three provider sources. It checks local proofs and then constructs a closed result for the three exact rendered F2 tables. Swapped provider terms, a substituted equivalent image, local evidence alone, a missing or incorrect refinement and reordered bindings must fail. The same transitive axiom audit applies.

The [driver](../../tools/relay_contracts.py) compares the [Lean interpreter](../../lean/RelayCorpus.lean) and [Rust fixture](../../profiles/composition/relay.rs) against a separate arithmetic oracle on all 65,536 ordered byte pairs for each of six observations. Both Rust optimization levels must match. The phases `relay.corpus`, `relay.controls` and `relay.replay` bind the same A3 parent checker, relay checker, packet, expected observations and image set. [Proof tests](../../lean/RelayTests.lean) exercise fault propagation, event restrictions and refinement direction. [Driver tests](../../tests/test_relay_contracts.py) check artifact deltas, the witness and measurement scope.

The formal caller semantics start at the typed F2 graph. The provider sources retain their original R0 interpretation. The Rust caller fixture is differential evidence only. The renderer, source interpretation, proof worker, host and tools remain trusted. No native binary, arbitrary source extraction or release claim follows.
