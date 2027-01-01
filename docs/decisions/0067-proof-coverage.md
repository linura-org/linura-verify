# 0067 · Trace requirements through six coverage views

> **Current cross-reference.** J16 traces a requirement to its proof obligations. [J17](0068-trust-paths.md) follows the assumptions still used along those paths.

A theorem can mention the right function and result while requiring its caller to supply the result as an assumption. A list of names cannot detect the loss. Compare the direction and conclusion of each required statement, follow its premises and show exactly which observations depend on it.

## Read the report

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Keep the revision and the five `Proof coverage` JSON records. The first four cover both [A2 callers](0015-shared-contracts.md) for each pair of provider and contract revision. The last covers both [R0 entries](0007-source-decisions.md). Each record describes one experimental replay. It has no authorization role.

The [projector](../../tools/proof_coverage.py) binds the target, configuration, subject, checker, packet, entries, required statements, premise links, expected uses and exclusions into one scope. Inspect each view independently. In `expected`, an entry and item name lead to the obligations in `needs`. The zero-based indices in `matched` and `gaps` partition those uses. A gap names its entry, missing guarantee and unresolved obligations. Each obligation appears once in `obligations`. Its reverse `uses` list points back to every view and row that depends on it. The `blocked` list names unresolved direct premises. Exclusions have their own reasons and never count as matches.

| View | What the row covers |
| --- | --- |
| Implementation | Each resolved body, local initializer, expression path, checked arithmetic fault site and ordered call. The bridge covers interpreted operations even when a separate safety proof rules out an actual fault. |
| Specification | Mandatory domain, formula, required cases and branch witnesses for R0. A2 callers each have their own byte-pair specification and share the selected interface. |
| Behavior | Progress, absence of faults, empty event trace and exact result. A source observation needs the model projection and its bridge. Each A2 linked theorem constrains the complete caller behavior. |
| Proof | Each R0 graph node and direct premise. Each A2 caller depends on the checked import, which in turn needs the provider. |
| Correspondence | The R0 source-to-model mapping, or the A2 provider mapping, interface adaptation and ordered caller rendering. No claim follows for a compiled image. |
| Trust | Each declared premise and its use, the experimental authority, checker and validity for this replay, plus the observed axiom audit. These are assumptions about execution and interpretation. The checks cannot establish the truth of host assumptions. |

For example, find `result=Fixtures.credit` in the behavior view. Its `credit/F` obligation comes from the functional field of the checked conjunction. Its `credit/B` obligation connects that model to interpreted Rust. Removing B leaves the local functional proof visible while opening every source behavior that uses B. In A2, `adjust` occurs once in the obligation inventory. Both `available` and `shortfall` need that same checked import.

## Evidence and controls

R0 constructs its [original plan](../../tools/source_decision.py) before fresh isolated replay and verifies the complete chain and exact source mappings. The formula, cases, witnesses and [registry](../../contracts/claims.json) bind the projections. The layer inventory supplies the implementation exclusions. Every projection of a conjunction carries the root's transitive axiom audit. No smaller per-field axiom set is inferred.

The A2 adapter uses the simultaneous [caller check](../../lean/A2Bridge.lean) inside [A3 replay](../../lean/A3Replay.lean). It checks the ordered caller inventory and current source bindings and derives the identities from the provider, proof term, checker, revision and dependency graph. Its projection identities describe the interpreted A2 statements under these definitions. The A2 premises follow the reviewed local profile. Neither experiment evaluates a protected deployment policy, clock, revocation history or a future trust snapshot.

The [negative cases](../../tests/test_proof_coverage.py) exercise the existing disposition precedence on scope-qualified findings. The diagnostic summaries cannot be imported as evidence.

- **Q03.** For each real arithmetic proof, the [kernel control](../../lean/ProofCoverageTests.lean) checks a proof of `M0.Correct p s → True`. The same declaration name and proof fail at the required `M0.Correct p s`. The original projection then passes in a fresh environment. The separate report control moves a conclusion to the hypotheses, keeps all names and records the lost behavior and invalid evidence.
- **Q10.** Omit a bridge and expect an inconclusive result. Reverse the relation and expect invalid evidence. An absent shared import blocks both caller guarantees.
- **Q17.** Split a synthetic copy of the requirement inventory across two labeled targets. Each half remains incomplete. Combining all labels under either target fails the scope check. Neither simulated target represents an actual machine run.

The [benchmark](0013-replay-measurements.md) links `j.coverage.r0` to the R0 plan and packet and `j.coverage.a2` to the A3 checker. It requires both ordered entries per profile and four distinct caller report identities. The R0 phase includes an additional source replay before the disposable Q14 edits. The A2 phase projects the existing checked calls.

## Limits

Trust the existing replay kernels, profile definitions, build inputs and execution host as before. Report accuracy additionally depends on the diagnostic mapping from checked propositions to row names. A saved transcript cannot establish proof validity. The adapter handles only complete positive observations from these two profiles. Missing and altered evidence controls operate on in-memory diagnostic copies. Failure of an actual worker still stops the build. The experiment adds no grammar, admission rule, qualified target or proof of arbitrary statement equivalence.

[Composition coverage](0098-composition-coverage.md) adds four separate records under the heading `Composition coverage`. These trace the external theorem and the original F2 exports while keeping the incompatible image separate.
