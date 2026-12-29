# 0016 · Prove an external result across components

[A3/v1](../../ROADMAP.md#composing-verified-components) adds a source experiment to `make check`. It reuses the existing provider proofs, [direct calls](0015-shared-contracts.md) and [source guarantees](0006-source-correspondence.md#reviewing-the-caller-guarantee). The new obligation is to prove what follows from their connections.

## What the caller receives

For every ordered byte pair the [distance function](../../profiles/a3/distance.rs) must terminate with the absolute difference, without arithmetic faults or external events under the reviewed interpretation and adequate resources. Read the [external goal](../../lean/A3Distance.lean) first. `System` binds five source texts and the complete observation. It has no open premise about an internal call.

| Component | Local guarantee | Obligation at the connection |
| --- | --- | --- |
| `available` and `shortfall` | Clamped subtraction in opposite orders through one selected provider | At least one result is zero. Both values are bytes, so their sum fits. |
| `credit` | Saturating addition on the full byte square | On the reachable inputs it implements exact addition. Its larger input domain is safe. |
| `distance` | Return the larger input minus the smaller | The sum of the two differences equals this independent specification. |

The direction matters. A provider that only accepts sums up to 255 cannot replace saturating addition for all calls. At (254, 2) the old call is valid and the replacement need give no answer. Even with all the right components, passing the first difference twice violates the sum bound at (255, 0).

## Composition rule

The [Lean rules](../../lean/A3Composition.lean) separate interface refinement from call-site reasoning. `Refines offered required` checks that every required input satisfies the offered precondition and every offered outcome on those inputs satisfies the required postcondition. The relation is transitive. `Meets` also requires progress on every admitted input. An empty relation cannot discharge this obligation.

`chain` executes in source order, propagates the first fault and concatenates event traces. `compose` takes two established source behaviors, a component meeting the final contract, and a proof that both intermediate results establish the precondition and imply the requested observation. This rule is reusable for other component triples in the byte profile. The worked graph has two independent calls followed by one call on their results. Structural evaluation and acyclic calls supply termination for this interpretation.

## Offline checks

1. The [driver](../../tools/a3.py) resolves ordered use sites, declarations, intermediate slots and import roles. Its graph includes the A2 dependencies, the final source and proof, the refinement and the system goal. Consumer inputs bind target settings, definitions, checker and contract revision.
2. The [worker](../../lean/A3Replay.lean) receives two canonical model terms. It reconstructs the [A2 proof expressions](../../lean/A2Bridge.lean) and the credit guarantee, then checks one closed term against `Replay.distance` in the kernel. It audits transitive axioms and keeps the local findings. A prior report or a previously installed proof declaration cannot supply an edge.
3. The build tests all four combinations of the two subtraction providers and the two shared contract revisions. Selective replay must agree with clean replay. A changed binding rechecks the system root. Returning to the original inputs must reproduce the original observation. The `A3 replay` record includes the per-binding audits and work traces.
4. Missing or substituted packet entries and an altered final call must leave both output files empty. Incomplete terms, exchanged proofs and duplicated branches must fail against the original goal. [Lean tests](../../lean/A3Tests.lean) challenge direction, domain, progress and effects. [Driver tests](../../tests/test_a3.py) cover cycles, revocation, source drift and incomplete inventories.
5. Rust at optimization levels 0 and 3 runs both provider bindings on all 65,536 input pairs against an independent absolute-difference calculation. These executions check the harness and implementations. The theorem concerns interpreted source.

## Review boundary

The contract inventory, exact renderer, resolved call semantics, driver-selected Rust bindings, shared primitives, Lean kernel, worker, toolchain and host remain trusted. Review these alongside the requirement. This profile does not interpret general crates, recursion, arbitrary signatures or compiled binaries. It issues no public admission decision. The [existing dispositions](../admission.md#3-decision-procedure) distinguish an explicitly open bridge from a false proof or an incomplete packet claiming success. The updated worker allowlist changes checker identities. Review plans and use the [existing migration procedure](0010-local-trust.md#migration-and-evaluation) before policy-bound reuse. Independent review and release qualification remain open.
