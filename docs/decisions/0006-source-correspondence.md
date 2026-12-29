# 0006 · Check both sides of the arithmetic source mapping

Experimental work on [S2](../../ROADMAP.md#first-release) under the [arithmetic/v1 contract](../first-profile.md#source-correspondence).

## What the build checks

Run `make proofs` once and then `make verify-source` offline. The source command consumes the saved packet and never executes the proof producer. The shorter `make verify` checks M0 only. The full `make check` command exercises both consumers using a temporary packet after removing the original build. The source consumer gets the two Rust files, pinned configuration, reviewed definitions and arithmetic fixtures. It does not need a Cargo workspace or the producer checkout.

1. The [R0 parser](../../tools/r0.py) reads bytes before any newline conversion. It records the original SHA-256, function and parameter declarations, typed locals and every use with half-open byte offsets, slot and declaration span. Each initializer sees only earlier declarations. The parser consumes the whole file and compares the ordered names and operator tree to the model. The driver checks the contract revision, layer coverage and complete entry list before calling rustc. It limits each source to 65,536 bytes and caps parser and expression depth at 128. Exhausting a bound leaves the check incomplete.
2. The [driver](../../tools/native.py) invokes the pinned `rustc` on each file separately as a 2024 library for `x86_64-unknown-linux-gnu` with overflow checks on and unsafe code forbidden. It requires successful metadata emission and checks the source bytes again. The source report records the source identity, flags, toolchain and binding map. The executable corpus still covers both debug and release.
3. The [reviewed source trees](../../lean/SourceUnits.lean) use ordered declaration positions for variables. The [source interpreter](../../lean/R0.lean) evaluates the trees directly. Its translation to M0 preserves the exact operators, operands, branch order, local initializers and slot references. Structural induction proves equal outcomes for every input, including arithmetic faults. The first fault stops evaluation. A conditional observes only its selected arm.
4. In the restricted worker the [consumer](../../lean/SourceReplay.lean) constructs each expected statement from the original bytes, local function, model, contract and branch witnesses. The kernel checks that printing the resolved source tree gives exactly the input and that lowering gives exactly the expected model. The [composition theorem](../../lean/SourceClaims.lean) combines this bridge with the corresponding decoded proof of D, T, S, F and E. For every input pair it establishes a completed, effect-free execution with the specified result. All executions agree with the model. The consumer uses the M0 goal table to select the model, specification and witnesses. It audits transitive axioms under the same policy.

The canonical printer deliberately narrows the worked examples. The parser can understand more than one spelling, but even adding one space invalidates the exact source proof. Checking a different file requires its own reviewed source tree and proof. An optimizer could preserve every addition result after swapping the arguments. That transformation still fails the structural check.

## Reviewing the caller guarantee

Start from the [S0.1 requirements](../first-profile.md), then read the two goals in [SourceReplay](../../lean/SourceReplay.lean). For the exact text of each function, [`R0.Guarantee`](../../lean/SourceClaims.lean) specifies the complete observation for every pair of bytes. Its forward direction excludes any other return, arithmetic fault or external event. Its reverse direction requires the specified execution to exist. Structural recursion supplies termination in this interpretation with adequate resources.

| Requirement and expected result | Replayed model and source bridge | Caller goal | Distinguishing input |
| --- | --- | --- | --- |
| [Credit](../first-profile.md#saturating-addition) returns `min(255, used + amount)` over natural numbers | `Replay.credit` → `Replay.creditBridge` | `creditGoal` | At (0, 0) constant 255 fails. At (254, 2) wrapping gives 0 instead of 255. |
| [Remaining](../first-profile.md#clamped-subtraction) returns the natural difference, floored at zero | `Replay.remaining` → `Replay.remainingBridge` | `remainingGoal` | At (5, 2) reversed operands give 0 instead of 3. |

The [shared bridge](../../lean/SourceBridge.lean) applies `R0.observable` to the same composed proof term and checks the resulting theorem in a fresh kernel declaration. This discharges the model and mapping premises. The check must add no axioms to the audited bridge. The two small goal expressions deliberately spell out the caller's formulas independently of the M0 goal table. Changing a definition behind an unchanged name must still satisfy the reviewed formula by definitional equality. A mathematically equivalent reformulation may require review. The [A1 experiment](0012-entry-inventory.md) uses the same theorem with the specification from each typed entry.

Replay substitutes the other function's formula at the caller boundary while preserving all six internal obligations. The kernel must reject it at that boundary before the worker can publish results. During `make check`, the [source regressions](../../lean/SourceTests.lean) challenge the guarantee with a constant return, a deleted input, an empty relation, reversed arguments, an extra fault and an extra event. These are focused Q03, Q04 and Q21 checks. For [independent review](../qualification.md#1-maturity-and-release-evidence), record the exact revision, goal, assumptions, witnesses and any unmet requirements. The [diagnostic explanation](0008-offline-interface.md#reviewing-a-guarantee) helps locate each root. It cannot establish that the requirement itself is adequate.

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
