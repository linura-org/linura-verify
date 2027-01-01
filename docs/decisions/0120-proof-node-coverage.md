# 0120 · Check the nodes reachable from each transported M0 proof root

## Decision

Extend [J16 proof coverage](0067-proof-coverage.md) inside the three
[M0 proof terms](0005-model-replay.md). A finding can name the right
theorem while its supporting graph contains a detached subgraph. Counting
edges alone misses that case. Two arguments can even use the same node.

Keep the existing [proof decoder](../../lean/ProofReplay.lean), its depth,
size and backward-reference checks, kernel replay and axiom audit. Add a
separate build-time check on the same packet in the producer-free workspace.
It uses the existing isolation rules for checked bytes and inventory.
The public evidence format, commands and acceptance rules stay unchanged.
A changed checker identity requires the existing
[policy migration procedure](0010-local-trust.md#migration-and-evaluation).

## Graph argument

[ProofNodes](../../lean/ProofNodes.lean) interprets all nine constructors.
Applications and binders have two ordered child slots. A let has type, value
and body slots. A projection references only its structure term. Its field
index, bound variable indices, constants, literals and universe levels
supply no child references.

Every reference must point to a strictly earlier node of the same term.
Under that condition `coverage` proves that every index is reachable from
the final node exactly when every earlier node occurs in a parent. Following
parents strictly reduces the distance to the end. Conversely a path to any
earlier node must enter it through a parent. This argument would fail for
an isolated cycle that supplies its own incoming edges.

The executable check requires a nonempty term of at most 32,768 nodes
and one valid parent witness for each earlier node. The theorem `sound`
proves the order and exact reachability result for any passing witness.
An incorrect witness generator cannot manufacture a path. The transitive
axiom audit permits only propositional extensionality.

## Validation

Run `python3 -I -B tests/test_proof_nodes.py` for graph and measurement
controls and `make check` for the integrated offline experiment.
The [isolated check](../../lean/ProofNodesReplay.lean) builds certificates
on the real terms and returns every ordered use, including duplicates.
The [Python comparison](../../tools/proof_nodes.py) walks from each root
independently and compares the entire report and the first parent at
every position. It binds the `j.coverage.nodes` measurement to the same
packet as cold replay and records counts separately for credit, remaining
and the safety refutation.

Detach a real root, drop a parent witness, substitute an unrelated parent,
exercise self and forward references and omit a child while retaining two
uses of another. Keep a positive shared graph. Graph coverage alone says
nothing about typing, theorem identity, axiom policy, source fidelity or
the semantics of a proof. The relationship between the decoder's hash set
implementation and the mathematical condition remains outside the proof.
No external object imports, admission decisions or release claims change.
