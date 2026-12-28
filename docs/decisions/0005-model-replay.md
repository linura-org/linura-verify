# 0005 · Replay closed proof terms in a fresh Lean environment

Experimental decision for [S1.3](../../ROADMAP.md#first-release). This is a development format for the [two arithmetic models](../first-profile.md#lean-model-proofs). The versioned evidence protocol and release policy are unchanged.

## The boundary

[Proof production](../../lean/ProofExport.lean) can use tactics. The exporter inlines local theorem dependencies and writes only the resulting terms. It omits nonsemantic binder names and source positions. The driver discards the producer build directory before replay.

The [consumer](../../lean/ProofReplay.lean) builds the following goals from local definitions, in order.

| Position | Expected proposition | Scope |
| --- | --- | --- |
| 1 | `M0.Claims Fixtures.creditModel Fixtures.credit Fixtures.creditCases` | Five claims about saturating addition |
| 2 | `M0.Claims Fixtures.remainingModel Fixtures.remaining Fixtures.remainingCases` | Five claims about clamped subtraction |
| 3 | `¬ M0.Safe Fixtures.badGuard` | Refutation for a separate, deliberately faulty program |

The consumer supplies the theorem names, types, model and axiom policy. Each proof enters a fresh copy of the same environment through the kernel's checked declaration API. Lean collects the transitive axiom dependencies of the resulting theorem. Only `propext` is permitted in this experiment. The temporary declaration is discarded even on rejection. An incomplete packet cannot pass. A compiler failure or resource limit stops the build and establishes no claim.

## Transport and limits

[Version 1](../../lean/ProofData.lean) uses Lean 4.37.1's compact JSON representation of a packet tagged `m0-proof-terms/1`. The decoder requires a byte-for-byte round trip. Each of the three entries is a graph of closed, monomorphic proof syntax with backward references and a single final root. The checker rejects disconnected nodes, loose variables and unsupported forms. The driver limits the file to 1 MiB. Each term has at most 32,768 nodes, depth 512 and universe levels up to 16. Kernel calls have finite heartbeat and recursion limits. These are experimental build limits.

This experiment shares the pinned Lean kernel and standard library with the producer. The consumer trusts the reviewed [evaluator](../../lean/M0.lean), [claims](../../lean/M0Claims.lean), [programs and witnesses](../../lean/ArithmeticModels.lean), [formulas](../../lean/Arithmetic.lean), decoder, statement construction, axiom traversal, driver and host. The Lean distribution uses the [pinned upstream license](https://github.com/leanprover/lean4/blob/v4.37.1/LICENSE). No additional package is required.

## Alternatives and open questions

Compiling producer source on the consumer would execute tactics. Importing a supplied `.olean` would put producer declarations on the import path. Checking a printed axiom list would trust the producer's report. The data-only experiment rechecks the submitted terms using the same kernel implementation. A second kernel would give stronger independence.

Use only repository-generated packets. JSON parsing precedes graph validation. Isolation against hostile inputs, independent host qualification, conflict quarantine, persistent evidence identities, Rust correspondence and release authorization remain open. The [negative tests](../../lean/ReplayTests.lean) exercise missing roots, swapped proofs, a contradictory precondition, proof holes, a disallowed axiom behind another theorem, malformed graphs, logs and wrong scope. These are regressions toward [qualification](../qualification.md), without a change to admission status.
