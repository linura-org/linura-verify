# 0006 · Check both sides of the arithmetic source mapping

Experimental work on [S2](../../ROADMAP.md#first-release) under the [arithmetic/v1 contract](../first-profile.md#source-correspondence).

## What the build checks

Run `make proofs` once and then `make verify-source` offline. The source command consumes the saved packet and never executes the proof producer. The shorter `make verify` checks M0 only. The full `make check` command exercises both consumers using a temporary packet after removing the original build. The source consumer gets the two Rust files, pinned configuration, reviewed definitions and arithmetic fixtures. It does not need a Cargo workspace or the producer checkout.

1. The [R0 parser](../../tools/r0.py) reads bytes before any newline conversion. It records the original SHA-256, function and parameter declarations, typed locals and every use with half-open byte offsets, slot and declaration span. Each initializer sees only earlier declarations. The parser consumes the whole file and compares the ordered names and operator tree to the model. The driver checks the contract revision, layer coverage and complete entry list before calling rustc. It limits each source to 65,536 bytes and caps parser and expression depth at 128. Exhausting a bound leaves the check incomplete.
2. The [driver](../../tools/native.py) invokes the pinned `rustc` on each file separately as a 2024 library for `x86_64-unknown-linux-gnu` with overflow checks on and unsafe code forbidden. It requires successful metadata emission and checks the source bytes again. The source report records the source identity, flags, toolchain and binding map. The executable corpus still covers both debug and release.
3. The [reviewed source trees](../../lean/SourceUnits.lean) use ordered declaration positions for variables. The [source interpreter](../../lean/R0.lean) evaluates the trees directly. Its translation to M0 preserves the exact operators, operands, branch order, local initializers and slot references. Structural induction proves equal outcomes for every input, including arithmetic faults. The first fault stops evaluation. A conditional observes only its selected arm.
4. In the restricted worker the [consumer](../../lean/SourceReplay.lean) constructs each expected statement from the original bytes, local function, model, contract and branch witnesses. The kernel checks that printing the resolved source tree gives exactly the input and that lowering gives exactly the expected model. The [composition theorem](../../lean/SourceClaims.lean) combines this bridge with the corresponding decoded proof of D, T, S, F and E. For every input pair it establishes a completed, effect-free execution with the specified result. All executions agree with the model. The consumer uses the M0 goal table to select the model, specification and witnesses. It audits transitive axioms under the same policy.

The canonical printer deliberately narrows the worked examples. The parser can understand more than one spelling, but even adding one space invalidates the exact source proof. Checking a different file requires its own reviewed source tree and proof. An optimizer could preserve every addition result after swapping the arguments. That transformation still fails the structural check.

## Reading the result

After both units pass, the driver checks the staged inputs against the checkout and rereads the saved packet. It withholds the R0 report if either changed. A successful command prints one `R0 correspondence` record and [per-function decisions](0007-source-decisions.md). The earlier `M0 inventory` can appear even if source replay subsequently fails.

| Field | Meaning |
| --- | --- |
| `scope` | R0 under the reviewed arithmetic interpretation |
| `subject` | Digest of the two files, binding maps, compiler settings and version, contract, parser, source proof modules and M0 consumer identity |
| `packet` | Digest of the particular M0 proof bytes replayed for this subject |
| `roots` | Each required bridge with its model, specification, witnesses and audited axioms |
| `build` | Rust version, flags and source maps used in this run |

Changing a source or contract changes the subject even when outputs coincide. A new proof of the same statement can change the packet alone. The record describes the completed run. A future use still requires replay against current inputs.

## Trust and limits

The source interpretation follows the restricted grammar and checked arithmetic in the contract. It shares the M0 byte primitives, fault conventions and environment extension. The proof covers the resolved syntax and its printed text. It does not prove a general Rust parser correct, verify rustc name resolution, or establish compiler, binary or machine behavior. The driver, byte intake, source map diagnostics, Rust front end, Lean implementation, host and adequate execution resources remain assumptions.

The [parser regressions](../../tests/test_r0.py) cover malformed input, excluded features, span accuracy, shadowing, unreachable errors, grouping and an equivalent operand exchange. For each unit the kernel must reject changed source bytes, the faulty model, a different specification, different branch witnesses and the other unit's proof. The full check uses the reviewed, locally produced M0 packet. Admission of third-party Rust files, arbitrary contract formulas, portable R0 evidence and production decisions remain outside this experiment.
