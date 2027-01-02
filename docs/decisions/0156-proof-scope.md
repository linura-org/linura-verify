# 0156 · Verify scope on every use of a transported proof node

## Decision

[Graph coverage](0120-proof-node-coverage.md) checks that each proof
node is reachable from its term's root. A parent witness cannot establish
that a shared variable is bound on every route to that node. Consider a
lambda whose type and body both reference the same variable with index
zero. Both references point backward and every node has a path from
the root. The variable is bound in the body and free in the type.
The [ordinary decoder](../../lean/ProofReplay.lean) already rejects
this open expression. Add an independent structural argument over the
transported bytes in the same producer-free workspace.

## Scope certificate

The [checker](../../lean/ProofScope.lean) labels each operand with its
binder increment. A lambda, universal quantifier or let body contributes
one. Types, let values, applications and projection arguments contribute
zero. Preserve the order and multiplicity of the operand slots.
An index is metadata in a projection and a binder requirement in
a variable.

Generate one natural number per node in backward-reference order.
A variable at index `i` needs `i + 1` enclosing binders. For every
operand, subtract the local increment from its requirement with a floor
of zero. Take the maximum of the resulting requirements and the node's
own demand. The consumer checks every equation and table length,
the binder-index limit and the original graph certificate. A closed
root requires zero enclosing binders.

* `operands` relates the labelled slots to the existing child list.
* `sound` follows any path from the root. The available depth covers
  the required depth at every step. Every reached bound variable is
  therefore in scope.
* `complete` assumes a valid table and graph certificate. Given scope
  on every path, induction on the backward order bounds the demand at
  the root by zero. A valid certificate cannot exclude a closed term.

The second claim is conditional on a correct witness. A broken
generator can still cause refusal. Audit the transitive assumptions
through the generator, checker and both implications. Permit only
propositional extensionality.

## Validation

Run `python3 -IB tests/test_proof_scope.py` and `make check`.
The [isolated consumer](../../lean/ProofNodesReplay.lean) emits the
original graph and all three tables together. Keep the one MiB bound,
32,768 nodes per term, decoder depth limit of 512, exact packet
readback, kernel checks and existing graph controls.

The [Python comparison](../../tools/proof_scope.py) propagates the
minimum available depth from every parent, starting at the root. This
avoids expanding exponentially many uses. It checks every variable
against that minimum and separately compares the complete bottom-up
tables. The I1 `j.coverage.scope` row records each root's node count,
variable nodes, binders and maximum demand. It links the exact table
digest to the graph measurement and the same packet as cold replay.
The nested phase includes the shared isolated process. Do not add its
duration to the enclosing graph phase.

Controls include open roots, a shared type and body, a shared let
value and body, occurrences under different binder depths, the maximum
decoder depth, an index outside the transport limit, a wrong table
length and falsified entries. Compare each scope example with the
ordinary decoder. Scope does not imply typing or theorem identity.
The relationship between this model, the JSON representation and
Lean's internal expression operations remains a separate obligation.
This experiment changes no public replay rule, format, admission or
release requirement. Retain the existing [policy migration procedure](0010-local-trust.md#migration-and-evaluation)
for checker identity changes.
