# 0031 · Reconstruct R0 statements in Lean

## Decision

[J11](0011-admission-model.md#j11-statement-binding) binds a proved row to bytes supplied by the consumer. A selection can still describe a different contract. For example, change one required result in a contract object. Recompute the request digest and all later references, but keep the earlier case list inside the functional statement. A selection that repeats that mistake can pass J11.

[J12](../../lean/StatementConstruction.lean) accepts a typed R0 request and the two branch witnesses and ordered cases for the arithmetic contract. It validates the request under J6 and checks one to sixteen distinct input pairs in increasing order. Each witness and case contains three bytes. The arithmetic profile and specification name come from the encoding rule and entry. J12 requires the exact reconstructed contract object under the request's contract reference in the same J10 snapshot as the statements. Matching a digest alone would leave this comparison dependent on an injectivity assumption.

J12 constructs the selection in target order and J6 claim order. Each statement binds the framed request digest, target, claim, root, field, assumptions and direct prerequisites. The bridge projects the mapping from source to model. The functional statement also contains the contract. The checked selection uses J11's comparison directly. The checker reads the inventory once and returns only the previous decision identity or no identity.

| Result | Scope |
| --- | --- |
| `checkExact` | Success is equivalent to supported inputs, J11 success on the constructed selection and the exact contract in that snapshot. |
| `contractSupplied` | The consumer reader supplied those exact contract bytes and J8 checked their identity. |
| `withheld` | If the reader cannot supply the reconstructed contract at its declared reference, J12 returns no identity, even with a matching J11 plan. |
| `namedProjection` | Every requested target and required claim has a proved row with the constructed assumptions, prerequisites and exact statement bytes under its own checked reference. |

## Comparing trust for the same roots

| Dependency for each R0 entry and target | J11 | J12 development model |
| --- | --- | --- |
| Selection of B, D, E, F, S and T | Trust a consumer plan containing every projected byte. | Construct all rows using the typed request, formula, fixed R0 rules and framed request digest. Check contract and statement bytes against the reader. |
| Meaning of a field and its theorem | Trust the consumer's choice of semantics, domain, assumptions and projection. | The Lean encoding rules still require review against those semantics. No proof connects the generated JSON to the proposition checked by the kernel. |
| Consumer inputs and common dependencies | Trust request and policy selection, eligible findings, digest computation, decoder, stable reader, pinned kernel, axiom policy and host. | Retain these dependencies, including the source interpretation, model definitions and adequate resources. Formula validation checks shape and ordering. The source proofs still establish the required results. |
| Public replay | Trust the Python planner, front end, storage and decision procedure. | Unchanged. No reduced-trust replay profile is available. The comparison harness and its typed input adapter serve only development tests. |

Neither checker validates the correctness of the supplied digest function. The transitive axiom audit allows only `propext`. Withhold a digest answer or the contract and the development check cannot return a decision. Removing a required Lean declaration fails the build. There is no fallback to a supplied selection in J12. A future trust reduction requires an independently checked connection to public replay and withdrawal tests on that path.

## Reproduce

Run `make design` for the [adapter tests](../../tests/test_assurance.py) and `make check` with the pinned tools for Lean proofs, the axiom audit and both executable comparisons.

- [Planner comparison](../../tools/construction_checks.py) runs the actual R0 planner on the reviewed files with simulated build, checker and subject identifiers. Lean receives the typed inputs and a digest answer indexed by the exact frame. Compare the contract and all six canonical statement byte strings independently for each entry. Vary witness and case bytes, size, order, duplicate pairs, profile and digest availability.
- [J12 cold consumer](../../tools/cold.py) stages the admission and statement-construction modules without the assurance coordinator or producer modules. It feeds the typed projection transport to the real Lean consumer, compares every output against the planner, and rejects a mutated transport record. This remains a diagnostic comparison: it does not authorize requests or qualify a release.
- [Snapshot comparison](../../tools/object_checks.py) recomputes downstream records for two simulated targets. The graph and typed witness can agree on a reversed bridge, weaker field, wrong claim, changed premise or assumption list, swapped target or stale request. J10 passes those snapshots. J11 and J12 reject the changed rows. With a well-formed stale contract and otherwise matching statements, J11 passes and J12 refuses.

The snapshots use simulated findings. These comparisons do not run a new source proof, add a target, authorize a request or qualify a release.
