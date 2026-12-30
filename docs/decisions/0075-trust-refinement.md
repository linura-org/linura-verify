# 0075 · Replace one trusted checker step under a bounded refinement

## Decision

A checker step may be replaced only after the consumer reconstructs the exact
subject, request, target and bounded input domain. The replacement and the
original are compared under the same scope. The consumer records changed
steps, transitive dependents and shared nodes; it never treats a same-name
step as unchanged when its identity changes.

A missing refinement certificate is INCONCLUSIVE. A certificate is accepted
only when an independent verifier identity is bound to both inventory
identities and the exact domain, and every independently replayed observation
agrees. A changed output is INVALID and keeps the first counterexample.
Adding or changing a required premise is also INVALID; the replacement
cannot silently enlarge the trusted computing base.

## Reproduce

Run make design. The bounded checker in tools/trust_refinement.py uses three
explicit inputs and two checker inventories. The replacement changes only the
decoder identity, so its transitive affected set contains decode while the
shared definition remains visible. The tests cover missing certificates,
independent equivalence, changed outputs, forged observations, new premises,
scope drift, missing dependencies and dependency cycles.

This is a diagnostic refinement experiment. It does not prove arbitrary
program equivalence, authenticate a checker publisher, establish native
correspondence or authorize a deployment. The trusted inputs are the
canonicalizer, inventory parser, bounded output provider and independent
verifier implementation. Any policy-bound reuse needs a fresh trust migration.
