# 0098 · Trace the composed distance guarantee into the F2 image

> **Current cross-reference.** J16 extends the [six coverage views](0067-proof-coverage.md) across the A3 contract and F2 image boundary.

## Decision

Extend the [six coverage views](0067-proof-coverage.md) through
[component composition](0016-component-composition.md) and
[call lowering](0018-call-lowering.md). Cover the actual F2 exports
`available`, `shortfall` and `distance` under each of two providers
and two interface revisions. Keep the [incompatible image](0034-incompatible-components.md)
and its counterexample outside the restored claim.

The [projector](../../tools/composition_coverage.py) consumes the positive
and negative inventories from the same isolated A3 worker. It reconstructs
the five source bindings, ordered call slots, provider revision, combined
provider and credit packet, component dependencies and rendered image.
The two revisions of each provider share their proof terms but still have
distinct image commitments and coverage scopes. No findings from another
scope enter this projection.

## Read the graph backwards

For each `Composition coverage` line from `make check`, inspect
`restored.views.behavior` and follow each required goal to its direct
premises in `restored.obligations`. Each obligation includes reverse
indices into the six views. The support graph has three distinct boundaries.

* A2 maps the two calls to the selected provider in opposite argument
  orders. Removing the shared import loses both source guarantees.
* The A3 assembly needs the credit source guarantee, its refinement to
  exact addition on the reachable domain and the wiring argument that the
  two results fit in a byte and sum to the required distance. The report
  projects both internal steps under the complete `Replay.distance`
  axiom audit. They are dependencies of the checked assembly, not
  independent exported proofs.
* The exact image, ordered table preservation and three exported behavior
  fields come from one `Replay.compiled` proof. Each projection retains
  the complete audit. A missing assembly or image blocks that entire
  target conjunction. Local source results can still be visible.

The `incompatible` record names the other image, its local proof and the
checked violation at inputs 2 and 254. Local coverage alone yields
`INCONCLUSIVE`. The composed counterexample yields `REFUTED`.
The restored result covers only the original image with the credit edge.

## Controls and trust

Omit the routing proof and the refinement separately. Keep every local
finding and require a blocked external theorem. Move the F2 result into a
hypothesis, reverse or omit the image bridge and split coverage across
two simulated targets. Preserve the existing kernel controls for broken
composition, wrong images and incomplete proofs. The
[tests](../../tests/test_composition_coverage.py) also swap packet and
artifact identities, change the witness and substitute checker identities.

The `j.coverage.a3` measurement requires all four scopes and distinct
reports. It checks the recorded work against four A3 bindings, three
integration controls and six F2 export runs across the two providers.
The coverage mapping, decoder and rendering remain trusted
interpretations. No view supplies admission, native execution or release
qualification. Updated checker identities require the existing
[policy migration procedure](0010-local-trust.md#migration-and-evaluation).
