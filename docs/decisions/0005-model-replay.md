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

[Version 1](../../lean/ProofData.lean) uses Lean 4.37.1's compact JSON representation of a packet tagged `m0-proof-terms/1`. The decoder requires a byte-for-byte round trip. Each of the three entries is a graph of closed, monomorphic proof syntax with backward references and a single final root. The checker rejects disconnected nodes, loose variables and unsupported forms.

The driver checks the submitted bytes before Lean parses them. It shares the [structural scan](../../tools/repository.py) with the metadata fixtures. Each format keeps its own limits.

| M0 input | Experimental limit |
| --- | --- |
| File | 1 MiB of strict UTF-8 |
| Compact JSON | 16 nesting levels, 1,024 encoded bytes per string, 78 decimal digits per natural number. No fractions or exponents. |
| Term | 32,768 nodes, depth 512, binder indices below 512 and projection indices below 32,768 |
| Universes | At most 16 arguments per constant and levels from 0 through 16 |

The kernel also has heartbeat and recursion limits. Only after checking the last root and its axiom dependencies does the consumer write the checked bytes into its private build directory. The driver requires both a successful process exit and a fresh, byte-identical output. This detects a skipped command or incomplete handoff. The file has no authority outside that invocation.

This experiment shares the pinned Lean kernel and standard library with the producer. The consumer trusts the reviewed [evaluator](../../lean/M0.lean), [claims](../../lean/M0Claims.lean), [programs and witnesses](../../lean/ArithmeticModels.lean), [formulas](../../lean/Arithmetic.lean), decoder, statement construction, axiom traversal, driver and host. The Lean distribution uses the [pinned upstream license](https://github.com/leanprover/lean4/blob/v4.37.1/LICENSE). No additional package is required.

## Alternatives and open questions

Compiling producer source on the consumer would execute tactics. Importing a supplied `.olean` would put producer declarations on the import path. Checking a printed axiom list would trust the producer's report. The data-only experiment rechecks the submitted terms using the same kernel implementation. A second kernel would give stronger independence.

## Qualification coverage

Use reviewed development packets only. The [replay tests](../../lean/ReplayTests.lean) and [driver tests](../../tests/test_native.py) exercise the following parts of the [qualification matrix](../qualification.md#2-adversarial-qualification-matrix).

| Case | Current evidence and limits |
| --- | --- |
| Q01 | The offline build repeats replay in a minimal checkout after deleting the original build. Both runs use the same host and Lean distribution. Independent host comparison remains open. |
| Q02 | Missing and extra roots fail. Replacing the final refutation also fails after the first two proofs have checked. |
| Q03 | A swapped proof, a proof hole and a transitive dependency on classical choice fail. The latter two are also tested inside otherwise valid packets. |
| Q04 | A proof conditional on falsehood cannot discharge the original goal. The consumer fixes the full domain and branch witnesses. |
| Q09 | A success log fails decoding. A zero exit code without fresh checked bytes fails the driver. |
| Q11 | The refutation applies to the faulty guard alone. No theorem about the other programs contradicts it. Same-subject conflict quarantine remains open. |

The prototype does not isolate hostile inputs, persist evidence identities, establish Rust correspondence or authorize a release.
