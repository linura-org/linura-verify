# Roadmap

The first release will let a developer check a proof against a Rust function on an offline machine. It will support a small subset of Rust with two worked examples, [saturating addition and clamped subtraction](docs/first-profile.md). The checker will report the properties it established, the assumptions it used and any missing evidence.

The project is in design review. The [repository checks](CONTRIBUTING.md#local-checks) exercise an experimental implementation. The [status inventory](STATUS.md) records qualification separately. A stage owns the first test of each assigned case. Passing one regression does not close the entire case.

Run [continuous experimental validation](ARCHITECTURE.md#continuous-experimental-validation) alongside development. The [research milestone](#research-milestone) asks whether an independent reviewer can reproduce a claim. [S4](#s4--release-qualification) decides which profiles and configurations are ready for production. Each can advance on its own evidence.

## Implementation audit

Read each row within its stated domain. A design lists a requirement. An implementation provides executable code. An experiment records observations. A machine-checked proof establishes only its statement. Rust correspondence also needs a binding to the exact source, configuration and semantics. Consumer replay without the producer differs from a second team reproducing the result on a clean host. Only the [release gates](docs/qualification.md#4-reliability-and-performance) can qualify a declared combination after independent review. Use the [generated status](STATUS.md) to find inventories and measurement commands.

| Area | Evidence in the repository | Limit and next step |
| --- | --- | --- |
| S0 · Records and build | [Two encoders](tests/test_evidence.py) check the v1 vectors. [CI](.github/workflows/ci.yml) provisions tools, then runs the build without network access. | The [portable transport](docs/decisions/0076-portable-bundle-evolution.md) compares migrated v1 candidates against fresh R0 replay. [Local policy migration](docs/decisions/0010-local-trust.md) remains separate. General archive interoperability is open. |
| A, B · Owned elements | [Transfer and cleanup](docs/decisions/0049-owned-buffer.md) preserve the occupied prefix and account for every owner exactly once on normal exit. | A modeled client immediately drops returned owners. Rust comparison is finite. General destructor effects and unwinding remain open. |
| A, B · Partial construction | [Exit accounting](docs/decisions/0069-partial-buffer.md) covers an unpublished or rejected owner, normal cleanup, unwind, abort and unknown exits. | Rust tests inject unwind between operations. Panicking destructors and general Rust unwind semantics remain open. |
| A, B, D · Fixed-capacity buffer | [Initialized storage](docs/decisions/0041-fixed-buffer.md) preserves prior reads and the full state on rejection, with a bound on push sequences. | Rust differential tests and [allocation observations](docs/decisions/0060-buffer-allocation.md) leave a checked source mapping, general memory bounds and unsafe storage open. |
| B · By-value foreign calls | [Buffer ABI](docs/decisions/0078-buffer-abi.md) proves the field contract and checks an independently compiled C caller against a Rust provider at two optimization levels. | Linux x86-64 GNU only. Pointer, callback and unwind contracts remain open. |
| A, D · Binary parser | [Immutable views](docs/decisions/0030-length-field.md) give exact payload and remainder bounds. Lean proves the error order and a seven-step work limit. | The Rust implementation has differential tests. A checked Rust mapping, lifetime semantics and native bounds remain open. |
| A, D · Field sequences | [Nested parsing](docs/decisions/0055-field-sequences.md) proves exact consumption, first-error offsets and a work bound for repeated fields at any finite depth. [Live continuations](docs/decisions/0081-sequence-frames.md) give the exact logical slot threshold for that report. | The Rust fixture uses a byte depth. Physical stack use and source correspondence remain open. |
| A · Shared views | [Borrowed spans](docs/decisions/0044-shared-views.md) stay readable through other returns. Expired loans cannot revive, and live loans exclude mutation and drop. | [Scoped reborrowing](docs/decisions/0082-span-reborrow.md) covers one nested path with sequential siblings. Mutable references and a proof of Rust lifetime inference remain open. |
| B, D · Allocation observations | [Allocator callbacks](docs/decisions/0060-buffer-allocation.md) cover byte buffer success, rejection, iteration, indexing and cleanup on ordinary exit and caller unwind. | Finite checks detect temporary allocations. General memory bounds and an unsafe buffer implementation remain open. |
| A, B, C · Lifetime across calls | [Helper effects](docs/decisions/0070-helper-lifetime.md) can invalidate a borrowed view or a FIFO head ticket despite dominating acquisition. | Finite schedules make outside interference explicit. Unobserved transitions and general program coverage remain open. |
| S1 · Model | [Lean proofs](lean/ArithmeticProofs.lean) cover both arithmetic models. [Replay tests](lean/ReplayTests.lean) challenge the expected statements and axioms. | Replay runs without the producer but uses the same Lean kernel. Track J evaluates a second kernel separately from the admission rules. |
| S1 · Proof workers | [Scripted assembly](docs/decisions/0032-frozen-goals.md) compares bounded attempts against the same three consumer goals and repeats replay after producer removal. | Both paths share the authored lemmas. Human effort and independent discovery remain unmeasured. |
| S2 · Source | [Preservation](lean/R0.lean) applies to resolved R0 syntax. The [source consumer](lean/SourceReplay.lean) checks exact text against [two reviewed trees](lean/SourceUnits.lean) and derives each [caller guarantee](docs/decisions/0006-source-correspondence.md#reviewing-the-caller-guarantee). | The [driver](tools/native.py), [registry checks](tools/repository.py) and [goal table](lean/ProofReplay.lean) name the examples. [Adding cases](docs/decisions/0007-source-decisions.md#try-a-contract-change) leaves the universal formulas fixed. A1 exercises entry selection separately. |
| S3.1 · Decisions | [Interface tests](tests/test_interface.py) cover pinned plans, partial results and interruptions. [Decision tests](tests/test_evidence.py) cover conflicting findings and attempts to pool targets. | The [Python evaluator](tools/evidence.py) remains trusted. J1 proves invariants of the typed model. |
| S3.2 · Recovery | [Storage tests](tests/test_storage.py) cover killed writers, synchronization failures and named attempts. [Cold replay](tools/native.py) removes the original packet and checks both graphs again. | The reservation survives only while its local marker is retained. [Q14](#selective-replay) compares selective and full replay in one process. Stored replay still checks the entire request. |
| J1 · Admission | [Typed proofs and differential cases](docs/decisions/0011-admission-model.md) check acceptance and precedence. | J2 checks reference equality. The Python implementation still needs a refinement proof. |
| J · Proof coverage | [Six views](docs/decisions/0067-proof-coverage.md) trace R0 requirements and two A2 callers to checked roots, bridges and shared premises. | [Composition coverage](docs/decisions/0098-composition-coverage.md) follows distance to three F2 exports and separates the refuted image. Broader profiles and trust changes across revisions remain open. |
| J2 · Reference binding | [Full references](docs/decisions/0011-admission-model.md#j2-reference-binding) bind six metadata links, required statements and checked candidates. | J3 checks individual reference bytes. |
| J3 · Reference decoding | [Bounded decoding](docs/decisions/0011-admission-model.md#j3-bounded-reference-decoding) checks canonical reference slices and their six links to the typed model. | J4 covers the converse for canonical encodings. |
| J4 · Reference completeness | [Round-trip proofs](docs/decisions/0011-admission-model.md#j4-reference-completeness) cover all permitted embedded reference encodings and both directions of byte-checked acceptance. | J5 checks where those links occur in accepted records. |
| J5 · Whole-record binding | [Reconstruction](docs/decisions/0011-admission-model.md#j5-whole-record-binding) binds the six references and typed rows to one exact graph, bundle and accepted decision for a fixed consumer context. | J6 adds the consumer request. |
| J6 · Request binding | [Request reconstruction](docs/decisions/0011-admission-model.md#j6-request-binding) checks all four accepted records and proves coverage for the requested target names and profile claims. | J7 checks the identities of those records. |
| J7 · Record identities | [Framing and link proofs](docs/decisions/0011-admission-model.md#j7-record-identities) connect all six links and the returned decision reference to the exact record bytes under a supplied digest function. | J8 checks the direct external references. |
| J8 · Direct object resolution | [Inventory proofs](docs/decisions/0011-admission-model.md#j8-direct-object-resolution) bind the direct references in accepted records to local bytes and count shared objects once. | J9 checks transitive dependencies. |
| J9 · Object dependencies | [Closure proofs](docs/decisions/0011-admission-model.md#j9-object-dependencies) cover exactly the reachable external objects and exclude cycles under a consumer decoder. | J10 bounds external object reads. |
| J10 · Bounded object reads | [Acquisition proofs and local tests](docs/decisions/0011-admission-model.md#j10-bounded-object-reads) check declared limits before opening external objects and bind reachable bytes to the consumer reader. | J11 binds the statements in this snapshot. |
| J11 · Statement binding | [Selection proofs](docs/decisions/0011-admission-model.md#j11-statement-binding) connect each checked row to the consumer's exact statement bytes for the request. | J12 constructs the R0 selection from typed inputs. |
| J12 · Statement construction | [Projection proofs and planner comparisons](docs/decisions/0031-statement-construction.md) bind the R0 statements and the arithmetic contract to one snapshot. | Verify the projection rules against kernel propositions and the concrete decoders. Connect public replay and identity computation to the model, enforce host quotas and check schema validation and non-accepted results. |
| J13 · Object dependency decoding | [Exact decoding and snapshot proofs](docs/decisions/0040-object-decoder.md) recover every ordered use in a development index and source-only I5 mappings. | Extend coverage to image and proof dependencies. Verify the remaining consumer decoders and their relationship to public replay. |
| J14 · Image imports | [Stack descriptor proofs](docs/decisions/0056-image-imports.md) recover the I5 artifact and ordered source uses and bind the image under J8 resolution. | Separate historical profile. Public admission and proof imports remain open. |
| S3.3 · Trust | [Policy tests](tests/test_trust.py) and [recovery](tools/trust_checks.py) exercise Q12, Q16 and Q20 against the [local policy](docs/decisions/0010-local-trust.md). | The consumer must protect its policy directory and clock independently of the evidence store. Only experimental evaluation is supported. |
| Q12, Q14 · Trust paths | [Historical inspection and selective replay](docs/decisions/0068-trust-paths.md) trace both uses of a shared premise through a proof replacement, changed meaning and separate revocation. | The replacement applies to an experimental M0 client. The R0 registry and full public replay remain unchanged. |
| A1 · Entry selection | A [typed inventory](docs/decisions/0012-entry-inventory.md) drives offline source replay for the two arithmetic functions and a strict threshold. | The closed grammar and public R0 scope remain fixed. Imports and calls are excluded. |
| A2 · Direct calls | [Two callers](docs/decisions/0015-shared-contracts.md) share a versioned contract. Replay checks provider replacement, changed imports and rejection of a locally correct but incompatible provider. | One direct tail call to a closed provider. A3 composes these calls under a restricted intermediate contract. |
| A3 · Component composition | [System replay](docs/decisions/0016-component-composition.md) discharges intermediate preconditions, directional compatibility and the external goal for both A2 providers and revisions. The [incompatible import experiment](docs/decisions/0034-incompatible-components.md) checks local results, a reachable failure and the restored F2 image. | One acyclic graph of byte functions. A4 extends extraction to other layouts. |
| A3 · Multi-hop contracts | [Ordered relays](docs/decisions/0058-relay-contracts.md) check provider refinement, intermediate frames and progress across acyclic F2 tables. | Pure binary byte functions. The caller proof starts at the typed table. Recursion remains open. |
| A4 · Rust extraction | [Source discovery](docs/decisions/0019-rust-extraction.md) resolves direct calls and modules into arbitrary ordered byte tables. | The front end remains trusted. A5 extends the signature grammar. |
| A5 · Scalar signatures | [Typed frames](docs/decisions/0020-scalar-signatures.md) check fixed-width integers, booleans and unit across variable-arity calls and returns. | Ordered signatures and value ranges in the interpreter. General source correspondence, aggregates and borrowing remain open. |
| A6 · Guarded returns | [Control flow](docs/decisions/0026-guarded-returns.md) preserves the first return or fault through lowering and direct calls. | The proof starts at the typed table. Mutation, loops and a general Rust correspondence proof remain open. |
| A7 · Terminating loops | [Invariant and rank proofs](docs/decisions/0037-terminating-loops.md) cover a byte state and guarded updates with preserved F3 outcomes. | Typed model and differential Rust fixtures. Loop extraction and general mutable references remain open. |
| A · Mutable leases | [Disjoint mutable spans](docs/decisions/0084-mutable-references.md) permit local writes while preserving other leases and excluding owner-wide updates. | The safe Rust fixture issues up to two leases. Mixed shared and mutable loans, general lifetime inference and source correspondence remain open. |
| F1 · Checked lowering | [Stack code](docs/decisions/0017-checked-lowering.md) preserves byte results, first faults and traces for the pure grammar. Replay checks the rendered target for every A1 entry. | One structured pass for arithmetic leaves. F2 handles direct calls. |
| F2 · Call lowering | [Ordered tables](docs/decisions/0018-call-lowering.md) preserve every entry and bind both direct callers and the composed result to one module. | Pure binary byte functions. F3 handles the A5 scalar grammar. |
| F3 · Scalar lowering | [Linked stack blocks](docs/decisions/0021-scalar-lowering.md) preserve results, first faults and traces across all A5 signatures. | The proof starts at normalized A5 and ends at the structured target. Native compilation and loaded images remain open. |
| F4 · Register lowering | [A flat register machine](docs/decisions/0036-register-machine.md) preserves observations for F1 programs that fit sixteen byte registers. Replay binds both images per A1 entry. | Forward branches and pure byte functions. Native encoding, linking and loading remain open. |
| F5 · Binary images | [Canonical encoding](docs/decisions/0045-binary-images.md) binds F4 instructions to exact bytes with round-trip, framing and execution proofs. | One abstract image with a single final return and up to 65,535 words. Physical encodings and loaders remain open. |
| F6 · Native instruction subset | [Arithmetic leaves](docs/decisions/0071-native-leaves.md) preserve F5 byte results, faults and caller state in an x86-64 model. Q05 rejects stale bytes before a fresh clobber refutation. | Three register-only leaves with a private convention. No platform ABI, loading or hardware execution evidence. |
| F, S4 · Relocated calls | [Consumer revalidation](docs/decisions/0095-relocated-leaf-use.md) checks an inert entry vector and withholds a modeled call after load-window withdrawal while retaining historical replay. | The platform observation and Python extraction remain trusted. Real loading and hardware qualification remain open. |
| D1 · Resource bounds | [Metered F3 execution](docs/decisions/0027-f3-resources.md) preserves outcomes and bounds work and logical frame allocation on every input. | Native time, peak live storage, allocation bytes and stack limits need target evidence. |
| D2 · Peak storage | [Live F3 slots](docs/decisions/0033-peak-storage.md) bound operand and frame occupancy across nested calls on every input. | Native layout, scratch space and physical stack sizing remain open. |
| D4 · Slot arena | [Byte reservations](docs/decisions/0053-slot-arena.md) cover every D2 sample under a consumer-selected layout and budget. | Relative addresses and a fixed 16-byte stride. No native stack or allocator guarantee. |
| I1 · Measurement | [Offline samples](docs/decisions/0013-replay-measurements.md) cover R0, A1, Q14 and trust recovery. | [Within-run checks](docs/decisions/0042-measurement-scope.md) link the source, compiler and trace inputs. Controlled host comparisons and release budgets remain open. |
| I2 · Dependency scaling | [Synthetic graphs](docs/decisions/0014-dependency-scaling.md) exercise Q14 up to 256 facts and 64 premises per fact. | [Matched controls](docs/decisions/0096-paired-graph.md) compare four Rust edits with selective and full A4 kernel work. Larger proof workloads remain open. Graph timings alone cannot predict kernel cost. |
| I3 · Guarantee comparisons | [Offline reports](docs/decisions/0008-offline-interface.md#reviewing-a-guarantee) trace each R0 entry to its source guarantee and separate plan and trust changes from evidence changes. | R0 snapshots remain single-target diagnostics. I4 checks explicit contract revisions. |
| I4 · Checked comparisons | [Directional proofs](docs/decisions/0022-checked-comparisons.md) compare named byte contracts and scalar ranges independently for each target and configuration. | I5 authenticates implementation bytes. Arbitrary predicates and changes to trusted premises remain open. |
| I5 · Historical identity | [Pinned revision matrices](docs/decisions/0023-historical-implementations.md) bind complete A5 sources and F3 images to the reviewed interpretation. | I6 checks bounded range contracts. Publisher provenance and native binaries remain open. |
| I6 · Implementation conformance | [Range replay](docs/decisions/0029-implementation-conformance.md) proves or refutes each normalized program against its own contract and transports the result to the exact F3 image. | Up to 32 scalar input tuples per root. Wider domains and general source correspondence remain open. |
| I7 · Partitioned conformance | [Adjacent intervals](docs/decisions/0051-domain-partitions.md) cover every input of a unary byte contract exactly once and compose the I6 claims on one A5 table and F3 image. | Offline experiment with at most sixteen intervals per goal. Wider types and multiple inputs remain open. |
| S4 · Release | [Qualification reporting](tools/verification.py) returns `INCONCLUSIVE` after replay and lists the outstanding gates. The [Q01 comparison](docs/decisions/0043-reproduction.md) checks two replay reports against independent pins. [Coverage comparisons](docs/decisions/0028-release-coverage.md) check observations against each scope’s complete inventory. | Independent host recovery, observed result validation, measured budgets and independent qualification of a release artifact remain open. |

## First release

```mermaid
flowchart TD
    A["S0 · Contract"] --> B["S1 · Model proof"]
    B --> C["S2 · Rust correspondence"]
    C --> D["S3.1 · Offline interface"]
    D --> R["S3.2–S3.3 · Evidence and trust"]
    R --> E["S4 · First qualified release"]
    C --> F["A · Source profiles"]
    C --> G["Compiler and target proofs"]
    B --> H["Optional proof automation"]
    B --> K["J · Admission rules"]
    D --> M["I · Measurement and comparison"]
    F --> J["Embedded system case study"]
    G --> J
    E --> J
```

### Delivery order

Choose work by the verification obligation it closes. Keep the existing stages, tracks and dependency order. Use this mix across a rolling window of comparable engineering effort. The letters below are **accounting labels only**. For example, spending on the F compiler track belongs under C here.

| Effort | Primary purpose | Target | Initial units |
| --- | --- | ---: | ---: |
| A | Rust semantics and source correspondence | 30% | 6 |
| B | End-to-end verification and composition | 20% | 4 |
| C | Compiler, native and hardware verification | 15% | 3 |
| D | Verifier assurance and production qualification | 15% | 3 |
| E | Real-world experiments and comparative research | 10% | 2 |
| F | Performance and development infrastructure | 5% | 1 |
| G | AI-assisted proof automation | 5% | 1 |

Use twenty units as an initial estimate. Adjust selection for actual effort, technical difficulty, outstanding obligations and prerequisite readiness. Correctness defects, a failing main, verification integrity, soundness, qualification regressions and blocking dependencies take precedence. Never treat these shares as PR quotas, split an implementation to meet a target, delay eligible work or reorder FIFO.

For each candidate, identify the existing obligation, missing or trusted bridge, components it connects, Rust constructs and workloads covered, research or qualification milestone, reusable semantics, current owner and reproducible acceptance test. Check active branches for dependencies and duplicate work. Prefer the largest useful gain among independent, ready changes. Record one primary purpose, optional secondary contributions and actual engineering time when measured. Compare [effort and verified integration](docs/decisions/0109-obligation-priorities.md) separately, with gaps visible. Routine CI, testing, reviews and repairs remain mandatory in every category.

Start with checked Rust mappings for the [binary parser, nested sequence and fixed buffer](#workloads-beyond-arithmetic). Reuse A1–A7 and the existing models. Follow each path through composition and consumer replay. Trace required missing links, environmental and compiler limits. Keep first-release R0 qualification progressing independently. Continue assigned infrastructure work. Select further optimizations against measured bottlenecks. Preserve optional tool comparisons and proof search under the [research milestone](#research-milestone) and [H1–H5](#ai-assisted-development).

Keep the storage and local trust regressions running as the evidence format evolves. Start three existing [expansion tracks](#expansion-tracks) before selecting an S4 candidate.

1. **J · Check the admission rules.** Keep the [typed acceptance and precedence proofs](docs/decisions/0011-admission-model.md) and minimized counterexamples as regressions. Apply the [J2 reference checks](docs/decisions/0011-admission-model.md#j2-reference-binding) at the boundary between metadata and typed inputs. Keep the [J5 and J6 checks](docs/decisions/0011-admission-model.md#j6-request-binding) for the four accepted records. Use [J7](docs/decisions/0011-admission-model.md#j7-record-identities) to check the record identities. Use [J8](docs/decisions/0011-admission-model.md#j8-direct-object-resolution) for direct external objects and [J9](docs/decisions/0011-admission-model.md#j9-object-dependencies) for their dependencies. Keep [J10](docs/decisions/0011-admission-model.md#j10-bounded-object-reads) for preflight and bounded reads. Use [J11](docs/decisions/0011-admission-model.md#j11-statement-binding) to compare statement bytes against the consumer plan. Use [J12](docs/decisions/0031-statement-construction.md) to reconstruct the R0 selection and check its contract. Use [J13](docs/decisions/0040-object-decoder.md) for the configuration and implementation import checks. Connect the public decoders and storage implementation to the model. Track the remaining [trusted components](ARCHITECTURE.md#checking-the-admission-rules) separately.
2. **A · Expand Rust support.** Keep [A1](docs/decisions/0012-entry-inventory.md) as the regression for adding a function without editing the evaluator, packet reader or CLI. Check all byte pairs for `threshold(value, limit)`, which returns `value` only when `value > limit` and zero otherwise. Replay offline and reject swapped parameters, a substituted proof and an omitted entry separately. Use the [parser and buffer](#workloads-beyond-arithmetic) to prioritize reusable language rules and their preservation proofs.
3. **I · Measure the existing path.** Keep the two-function baseline, A1, shared dependency changes and S3.3 controls in one harness. Repeat the measurements before and after changing replay. Extend the harness to [comparative experiments](#performance-and-tool-comparisons).

S4 qualifies only the declared release scope. Keep the experimental profiles, AI services and comparison tools optional so the offline build stays independent.

Start [H1 and the unassisted baseline](#ai-assisted-development) in parallel with A, I and J. Use the [first validation experiments](#first-validation-experiments) to check conformance, composition, replay cost and trust before expanding a claim. Continue resource and lowering proofs on the representations D and F already support. A missing workload feature should defer only the experiment that needs it. Keep optional comparisons outside the default build.

### S0 · Rust subset and evidence format

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S0.1 | Define the [arithmetic model (M0) and supported Rust grammar (R0)](docs/first-profile.md#model-and-source-claims), the claims for each and the assumptions they depend on. Document coverage and exclusions for all ten layers. | A reviewer can derive the [six proof obligations](docs/first-profile.md#obligations-for-the-example) from the contracts alone. |
| S0.2 | [Request, bundle, graph and decision schemas](docs/evidence-format.md). Canonical encoding, content identities, limits and status codes. | Independent encoders agree on canonical test vectors. Include malformed, unsupported, incomplete and conflicting inputs. Reject ambiguous encodings and unknown critical revisions. |
| S0.3 | [Standalone Rust workspace, offline fixtures, toolchain pins and threat model](docs/engineering.md#offline-build). Extend the existing checks to cover the build. | Reproduce the Rust and Lean build in a clean checkout with only the recorded dependencies. Run the corpus offline without AI, credentials or sibling repositories. |

Before choosing a proof format, export a proof and replay it in a clean environment. Document supported versions, licensing, rejected alternatives and the components that still require trust.

### S1 · Model proofs in Lean

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S1.1 | [Formal M0 syntax, evaluation, errors and natural-number specification in Lean 4](docs/first-profile.md#executable-m0-semantics). | The evaluator produces a result for every well-typed expression. Unsupported operations, empty domains and ambiguous bindings fail validation. |
| S1.2 | [Machine-checked proofs for both arithmetic functions](docs/first-profile.md#lean-model-proofs). | Replay the five model obligations in a clean environment. Exhibit a checked counterexample for a faulty implementation. |
| S1.3 | [Trusted statement reconstruction, axiom audit and offline replay](docs/decisions/0005-model-replay.md) with producer disabled. | Wrong theorem, proof placeholder, unapproved transitive axiom and source-scope request cannot pass. Q01–Q04, Q09 and Q11 apply. |

Publish replayable declarations, a transitive axiom inventory and the list of trusted components. If replay still requires running producer scripts inside the checker, the bundle stays experimental.

### S2 · Correspondence between Rust and the model

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S2.1 | [Closed R0 parser, type and feature checks](docs/decisions/0006-source-correspondence.md), pinned Rust build inventory, source map and independent differential corpus. | Every admitted construct has a documented interpretation. Extra items, macros, wrong widths and conditional configuration are caught. |
| S2.2 | Checked source-to-model correspondence for the R0 grammar, preserving all required observations. | Reject incorrect bindings, branches or arithmetic in the mapping. Reject a valid proof about a different model. |
| S2.3 | [Per-function source decisions](docs/decisions/0007-source-decisions.md) for both arithmetic examples. | The consumer can change the contract, see the new obligations and reproduce a scoped decision without modifying the evaluator. Q05, Q06, Q10, Q15, Q17 and Q21 apply. |

A source result requires proof that the model corresponds to the submitted Rust function. Until that proof passes, publish only the model result and identify the missing link.

### S3 · Offline replay

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S3.1 | [Shared library and CLI](docs/decisions/0008-offline-interface.md) for planning, proof import, replay, explanations, comparison and qualification. | Human and machine reports agree. Unknown statuses, malformed output and interrupted runs block acceptance. |
| S3.2 | [Isolated proof generation and local evidence storage](docs/decisions/0009-local-evidence.md), bounded decoding, dependency invalidation and cold replay. | Q07, Q08, Q13, Q14, Q18 and Q19 pass. Replay works after deleting the producer and caches. |
| S3.3 | Version negotiation, migrations, local trust policy, revocation and recovery tooling. | Q12, Q16 and Q20 pass. Revoke a checker after replay, restore an older store and attempt use with expired or missing trust data. Preserve historical bytes and withhold new authority until the current policy permits it. |

Publish candidate bundles with instructions for independent replay. Run the checker alongside existing builds without blocking them. Record disagreements and the cost of running each check.

### Selective replay

The [repository compilation experiment](docs/decisions/0092-incremental-invalidation.md) applies the selector to changing Python source inventories and compares every reused artifact with clean compilation. Extending this check to other artifact classes and independently qualifying any substitution for full CI remain open.

Run `make check` and inspect the `Q14` lines for expected and observed work. The [experiment](tools/q14.py) calls the [dependency algorithm](tools/incremental.py) on disposable inputs. Each R0 root imports its own ordered clauses. Both share a checked context and may depend on the same byte pair. The M0 packet check is independent of those clauses.

| Change | Kernel work on the selective path |
| --- | --- |
| Change a private requirement of `remaining` | Replay `remaining`. Reuse `credit` and M0. |
| Change the shared pair or only the shared arithmetic fixture bytes | Replay both R0 roots. Reuse M0. |
| Redirect one import, then remove another | Replay `credit` on redirection and `remaining` on removal. |
| Lose the index or delete its reverse edges | Replay all three roots. An unchanged request with a complete index reuses all three. |
| Deny the shared context, then restore earlier bytes | Refuse both imports before replay. Lifting the test denial requires a fresh run. |
| Interrupt after M0 or require a false result | Withhold both source decisions. Retry from scratch after interruption. Both paths must reject the false clause. |

The [comparison](ARCHITECTURE.md#reusing-evidence-across-changes) runs fresh Lean processes with the same pinned modules, proof packet and inputs. It compares the full canonical plans, inventories, assumptions, audits, findings, reasons and decisions before retaining one generation in memory. A second traversal checks the local denial. [Graph tests](tests/test_q14.py) cover incomplete graphs, cycles, disagreement and interruption. I1 measures [concurrent selective and clean callbacks](docs/q14-parallel-replay.md) separately from the enclosing comparison. The [S3.3 policy](docs/decisions/0010-local-trust.md) governs fresh evaluation separately.

The [Rust call graph experiment](docs/decisions/0035-call-graph-replay.md) applies the Q14 selector to two A4 closures. It compares selective and full checking after private and shared edits, direct import removal, index loss and stale-image repair. Read the `Graph totals` lines for the cost including recovery and the list of regressions.

### S4 · Release qualification

1. Freeze the exact R0 support matrix and performance budgets. In the [independent release review](docs/qualification.md#1-maturity-and-release-evidence), read the [instantiated theorem](ARCHITECTURE.md#reviewing-the-top-level-theorem) for each function against S0.1. Trace the S1 proofs through S2 correspondence. Use the [Q03, Q04 and Q21 regressions](lean/SourceTests.lean) to challenge weakened guarantees, lost inputs and missing behavior. Publish the language exclusions, remaining trust assumptions and observed failure modes.
2. Run all applicable [Q01–Q21 cases and release gates](docs/qualification.md) on the release artifacts. Link each case to its exact inputs, expected and observed outcomes, revision, reproduction command and independent review. Record any reviewed scope exclusions. Use the [measured baseline](#performance-and-tool-comparisons) and require clean replay by an independent reviewer.
3. Exercise installation, offline use, update, migration, rollback, incident response and disaster recovery. Publish the versioned evidence, operating guide, limitations and support commitments.
4. Authorize only the qualified profile and target combinations. Keep other profiles experimental. A regression can suspend a single combination without expanding trust elsewhere.

Qualification covers only the published subset and configurations. Arbitrary Cargo packages and compiled binaries remain outside the first release.

The [G1 withdrawal experiment](docs/decisions/0073-platform-premise-withdrawal.md) exercises Q13 and Q20 with two exact CPU simulation configurations. Losing one scratch slot withholds the larger simulation while historical replay and the smaller simulation still work. Both configurations retain all release gates.

## Expansion tracks

Each extension needs its own semantics, claims, passing and failing examples, replay tests and performance baseline. Qualify extensions independently so a project can adopt one without installing every backend.

| Track | Starts from | First deliverable | Limits to document |
| --- | --- | --- | --- |
| A · Safe Rust | S2 | Extend scalar calls with structured control flow. Prioritize checked length arithmetic, slices, indexing, borrowing and enums for structured parser results. Add loops with invariants and variants, generics and broader module support as workloads require. Compare extraction with Aeneas. | Require exact feature inventory, semantics and correspondence for each extension. |
| B · Unsafe and FFI | A's ownership model | Prove a fixed-capacity buffer's safe interface, initialization and drop invariants. Then validate one explicit foreign ABI contract. | Expose allocator, provenance, aliasing, unwinding and foreign assumptions. |
| C · Concurrency | A's state semantics | Verify a bounded queue's invariants and linearizability. Introduce weak memory, cancellation and progress separately. | Record scheduler bounds and fairness. Bounded schedules cannot establish unbounded progress. |
| D · Resources | S2 | Prove work and allocation bounds for a fixed-work routine. Extend to stack and deadline claims with target evidence from F. | Validate units and target assumptions separately from measurements. |
| E · Single-writer retries | [Committed-prefix recovery](docs/decisions/0047-prefix-recovery.md) | [Retry one request](docs/decisions/0052-log-retry.md) after publication or a crash without duplicating its slot. | Stable slot identity and intact history are required. |
| E · Replicated state machine | [Slot retries](docs/decisions/0052-log-retry.md) and a single writer order | [Replica agreement](docs/decisions/0074-replicated-retries.md) covers independent deliveries, restarts and ordered repair. | Agreement at equal progress assumes authentic prefixes and commands. Convergence requires publication of every missing slot. |
| E · Persistence and protocols | A's state semantics | Prove recovery of a small append-only log across modeled crashes. Then add retries and a replicated state machine. | State storage ordering, network and fault assumptions. Check repeated recovery. |
| F · Compiler and binary | S2 | Validate one lowering pass for R0, then one complete path through linking to a fixed ISA and loaded image. Compare verified compilation with per-artifact validation. | Require matching intermediate semantics and a checked observation relation at each step. |
| G · Devices and environment | F's target model for binary claims | [G1](docs/decisions/0054-workgroup.md) checks indices, barrier participation and launch preconditions for a tiled gather on the CPU. [G2](docs/decisions/0080-gather-numerics.md) checks two byte additions on the gathered neighbour, including overflow stages and wrapping. Connect the model to one GPU kernel and its memory semantics. | Identify trusted driver, compiler and device behavior. Keep CPU replay independent. |
| H · Proof automation | S1 | Compare human, automated and optional AI-generated proofs under identical goals, budgets and checker rules. | Use [H5](#ai-assisted-development) for cost and productivity. Reject weaker specifications and extra assumptions. |
| I · Integration and scale | S3.1 | Measure replay first. Add the offline Cargo/CI boundary already exercised by the native driver, then [host-independent extraction diagnostics for editors](docs/decisions/0083-editor-diagnostics.md). Optional isolated remote workers, policy distribution and registry mirrors remain later. | Test disconnection, tenant isolation, stale results and local replay without services. |
| J · Verifier assurance | S1 | Start with the [J1 admission model](docs/decisions/0011-admission-model.md). Connect it to the implementation, verify critical graph and policy checks, evaluate independent kernel replay and minimize trusted parsers. | Publish the remaining trust boundary and any common dependencies between checkers. |

### Coverage and native execution milestones

These priorities order work within the [existing tracks](#expansion-tracks). Start P0 with the current fixtures. Advance each P1 or P2 experiment when its own inputs are available. The [first release](#s4--release-qualification) requires no native correspondence proof or device lab. The case references below extend the [qualification experiments](docs/qualification.md#2-adversarial-qualification-matrix) for applicable profiles and retain their original owners.

#### P0 · Audit existing guarantees

| Track | Deliverable | Acceptance test |
| --- | --- | --- |
| A | Check the [body inventory](docs/decisions/0066-control-flow.md) and derive [per-body control flow](ARCHITECTURE.md#checking-control-flow-across-a-crate) from the A4 inventory and A6 guards. Use A7 for modeled loops. State where source correspondence ends. | Reject a missing fault edge and a redirected loop exit. Require a disconnected body in the crate inventory even when outside the selected entry. Omit a required root (Q02) and leave a call unresolved (Q06) in separate runs. |
| J | Generate [coverage views](ARCHITECTURE.md#auditing-proof-coverage) from the plan and replay results. Start with R0 and a multi-entry caller. | Keep all names present while moving the required conclusion into a hypothesis. Expose the missing guarantee. Remove a bridge and split evidence across targets. Check Q03, Q10 and Q17 separately. |
| I | Run the [P0 experiment](docs/decisions/0065-specification-mutations.md) on [specification mutations](ARCHITECTURE.md#testing-specification-adequacy) against the existing arithmetic and parser requirements. | Show that a range-only contract admits a wrong constant and a success-only implication permits universal failure. Restore the requirements and distinguish both errors. Include a proved equivalent change and an unresolved one. Reuse Q04 and Q21 for domain and behavior checks. |
| J, I | Extend the existing explanations and comparisons with [transitive trust paths](ARCHITECTURE.md#auditing-trust-across-revisions). | Discharge one of two uses of a shared premise. Change its meaning under the same name, then revoke it in a separate run. Require clean and selective replay to agree on affected roots and reasons under Q12 and Q14. |

#### P1 · Check paths and target behavior

| Track | Deliverable | Acceptance test |
| --- | --- | --- |
| A, B | Use normal buffer returns as the baseline. Prove cleanup after partial initialization and during unwind. Model abort separately. | Preserve the ordinary result while skipping or repeating a required drop. Check ownership of every initialized element on each exit. Withhold the cleanup guarantee for an unmodeled exit. |
| A, B, C | Compose resource lifetimes across calls. Use explicit interference assumptions for shared resources. | Release a resource in a helper between acquisition and use. Acquisition still dominates use. Require a checked violation of the lifetime contract. Repeat with an unrelated resource contract. |
| F | Connect one existing lowering to a [native instruction subset](ARCHITECTURE.md#connecting-native-instructions-to-a-loaded-image) with a stated calling convention. | Check encoded operations, results, faults and preserved state. Substitute a valid instruction that changes a preserved register while returning the same value. Reject stale evidence (Q05) and demonstrate the violation on the freshly bound image. |
| F, G, I | Extend the existing measurements to [comparable execution traces](ARCHITECTURE.md#comparing-executions-across-targets) on a pinned target. | Compare the same boundary inputs across optimization levels and the instruction model. Introduce a wrong fault observation, locate the first divergence and retain a reproducer. Exercise Q09 by offering a matching trace in place of a proof. |

#### P2 · Qualify the selected platform

| Track | Deliverable | Acceptance test |
| --- | --- | --- |
| F | Carry the instruction relation through object files, relocation, linking and loading. Reuse this evidence in [E2](#embedded-system-case-study). | Reproduce a valid load at an allowed address. Change a relocation target or startup dependency while retaining the original object proof. Require fresh correspondence for the resulting image under Q05 and Q10. |
| G, I | Use the [scalar repeat](docs/decisions/0097-scalar-repeat.md) to compare raw calls. Reproduce the target comparison on physical hardware independently of the original run. | Separate hardware from simulation. Keep an unavailable target open. Reproduce a disagreement and withhold the affected qualification until resolved. Repeat on a second target before claiming portability. |
| S4 | Apply the existing release gates to each proposed extension and its exact support matrix. | Replay offline without the measurement service. Withdraw a required platform premise between check and use. Confirm Q13 and Q20 preserve independent replay and withhold the affected action. Verify that unrelated source profiles still work. |

### Composing verified components

These experiments exercise the [composition rules](ARCHITECTURE.md#compilation-and-composition) within existing tracks. Start each when its inputs are available. S4 retains its current scope and evidence format.

| Owner and starting point | Deliverable | Exit test |
| --- | --- | --- |
| A · First profile with calls | [A2](docs/decisions/0015-shared-contracts.md) extends the [A1 inventory](docs/decisions/0012-entry-inventory.md) in a separate profile to resolve one [shared contract](ARCHITECTURE.md#specifications-and-change-control) for two callers and a replaceable provider. | Replay a compatible replacement offline. Change an imported definition without changing its signature. Recheck both callers and match clean replay under Q14. |
| A · Cross-component composition | [A3](docs/decisions/0016-component-composition.md) combines two direct calls with a provider whose guarantees imply the required contract on reachable inputs. | Check a closed external theorem. Reverse the refinement or corrupt an edge with all local proofs intact and require rejection. |
| A · Multi-hop composition | [Relay contracts](docs/decisions/0058-relay-contracts.md) reuse earlier callers in a six-entry system. | Prove the external theorem for two compatible final providers. Change a middle import and establish the reachable failure at the external result. |
| A · Source-driven call graphs | [A4](docs/decisions/0019-rust-extraction.md) discovers functions, nested calls and module paths from Rust files. | Reject incomplete inventories and cycles. Preserve call order, bind export names and compare every reviewed entry with Rust. |
| A · Cross-profile extraction | [Scalar pairs](docs/decisions/0048-scalar-pairs.md) compare A5 expressions and A6 returns across all ten integer types. | Preserve disconnected rows and reject arithmetic changes. Compare boundary faults across Rust, Lean and F3. |
| F, G, I · Scalar execution traces | [Keyed calls](docs/decisions/0072-comparable-execution-traces.md) compare exact A5, A6 and F3 observations with checked Rust at two optimization levels on Linux x86-64. | Reproduce an injected wrong panic report in one call. Q09 rejects the matched trace as a proof. |
| A · Typed scalar calls | [A5](docs/decisions/0020-scalar-signatures.md) checks mixed signatures, expression calls and checked integer bounds. | Reject width, signedness, argument, return and literal mismatches. Compare faults and successful returns with Rust. |
| A · Structured control flow | [A6](docs/decisions/0026-guarded-returns.md) checks ordered conditional returns and fallthrough. | Reject omitted or reordered guards and ill-typed skipped paths. Compare values and faults on the full reviewed domains. |
| F · First checked lowering | [F1](docs/decisions/0017-checked-lowering.md) composes the source and target proofs using the L8 observation relation and checks Q10 bridge mutations. | Prove the saturation case. Substitute a target proved correct for wrapping addition. Keep both local proofs. An open bridge yields `INCONCLUSIVE`, a false proof yields `INVALID` and a validated counterexample at `(254, 2)` alone yields `REFUTED` for the full-domain refinement. |
| F · Calls and composition | [F2](docs/decisions/0018-call-lowering.md) lowers the A2 and A3 calls with shared providers and ordered return slots. | Check all exports and all four bindings. Reject substituted images and changed call edges even when the external result agrees. |
| F · Scalar calls | [F3](docs/decisions/0021-scalar-lowering.md) lowers A5 during assembly and transports postconditions for every export. | Check all arities, first faults, branch selection and frame isolation. Reject a changed image with all source proofs intact. |
| F · Register allocation and branch lowering | [F4](docs/decisions/0036-register-machine.md) carries the F1 guarantee through register assignment, forward jumps and explicit traps. | Reject a changed F1 or F4 image and a seventeenth register. Refute a speculative addition before the saturation guard. |
| F · Binary register images | [F5](docs/decisions/0045-binary-images.md) checks a unique frame against the actual F4 lowering for each A1 entry. | Reject hidden instructions with invalid targets, reserved bits and a valid trap substitution. Exercise the longest legal jump. |
| D · Linked resource bounds | [D1](docs/decisions/0027-f3-resources.md) checks both cost metrics in export order against the exact F3 image. | Preserve early faults and lazy branches. Reject an understated component, missing entry and equal-cost image substitution. |
| D · Live storage | [D2](docs/decisions/0033-peak-storage.md) bounds F3 operand and frame peaks including suspended callers. | Exercise nested calls, faults and released locals. Reject altered peaks and arithmetic substitutions with equal costs. |
| D · Guarded resources | [D3](docs/decisions/0039-guarded-bounds.md) checks cumulative and peak bounds for ordered guards, fallthrough and linked helpers. | Exercise skipped calls and first faults. Reject a changed source with identical rendering and a changed guard with identical bounds. |
| D · Arena byte budget | [D4](docs/decisions/0053-slot-arena.md) places D2 operand and frame peaks in separate aligned regions of a 32-bit offset space. | Reject a changed partition at the same total size and a valid D2 program beyond budget. A concrete storage implementation still needs a correspondence proof. |
| J · First replacement of a trusted implementation step | [J15](docs/decisions/0075-trust-refinement.md) checks disposition priority against the [admission model](ARCHITECTURE.md#checking-the-admission-rules) and traces the affected roots before and after replacement. | Independently replay the replacement. Withhold its proof and confirm that the reduced-trust profile cannot accept. Never fall back to a more permissive policy. Retain any shared decoder, checker or host assumption still in use. |
| I · Existing S3.1 explanations and comparisons | [I4](docs/decisions/0022-checked-comparisons.md) extends [I3](docs/decisions/0008-offline-interface.md#reviewing-a-guarantee) with multi-target matrices and fresh implication checks. | Splitting a lemma with the same assumptions changes proof details only. Narrow the domain or add a trusted premise under the same root name and require the report to flag the change. Reports remain diagnostic. |
| I · Historical implementations | [I5](docs/decisions/0023-historical-implementations.md) replays both sides of an independently pinned comparison. | Swap the pins, alter a helper, or retain the old image after an equivalent rewrite. Require rejection without partial findings. |

### First validation experiments

Run these experiments independently using the [existing component proofs](#composing-verified-components). Use the same inputs to measure review and repair effort before and after an equivalent provider change.

| Question | Starting point | Evidence to collect |
| --- | --- | --- |
| Does a replacement satisfy its advertised contract? | [I6](docs/decisions/0029-implementation-conformance.md) extends the [I5 history example](examples/history.py). | Prove each normalized A5 program meets its own range contract on all admitted inputs. Transport the result to its F3 image. Check the source mapping separately. Replace `x + 0i16` with `x + 1i16` and rebuild the image and reviewed identities. At `x = 10`, the result 11 exceeds the upper bound. Require a checked refutation of conformance while identity and contract comparison still succeed. |
| Can small range checks establish a wider contract? | [I7](docs/decisions/0051-domain-partitions.md) partitions a full byte domain into eight I6 intervals. | Prove complete coverage and transport through the same F3 image. Reject gaps, overlaps and subject changes. Check violations at 0, 32 and 255. |
| Does integration catch an incompatible component? | A and F reuse the A3 and F1 controls. | Compare local checks alone with the composed theorem on the same incompatible interfaces. Show the exact missing implication. Restore the compatible provider and reproduce the external guarantee. |
| Does selective replay save work without changing the result? | I pairs [Q14](#selective-replay) with full replay on a real dependency graph. | Change a private fact, change a shared definition and remove an import in separate runs. Require identical decisions and reasons. Compare total cost including invalidation, fallback and repair. Publish regressions. |
| Did a refinement reduce trust? | J runs its trusted step replacement experiment above. | Compare the before and after [trust inventories](ARCHITECTURE.md#trusted-computing-base) for the same claim. Identify shared dependencies and any new premises that weaken the result. |

### Workloads beyond arithmetic

Start with the parser and develop the buffer against shared bounds and borrowing rules. Select a third-party API before tuning the implementation and reserve an unseen revision for evaluation. Record unsupported paths immediately. Use the [layer tests](#layer-roadmap) for initial failures. Start the queue and log when their state models are available.

| Workload | Track | First experiment |
| --- | --- | --- |
| [Binary parser](docs/decisions/0030-length-field.md) | A, D | For a length-prefixed field, prove termination, safe indexing and overflow-free length checks on every admitted slice. Return the specified payload and exact consumed length or the specified error. Reject truncation and length overflow. Test empty inputs, maximum lengths and trailing data. State the work bound in the model's units. |
| [Field sequences](docs/decisions/0055-field-sequences.md) | A, D | Require every nested payload to end exactly at its own boundary. Exercise empty fields, overflow, truncation and errors beyond 65,535 bytes. Reject a lost child fault or an offset reset at a nested boundary. |
| [Fixed-capacity buffer](docs/decisions/0041-fixed-buffer.md) | A, B, D | Start with safe indexing, initialized elements and a capacity invariant. Prove that a failed push leaves the full buffer intact. Reuse the contract for the L3 implementation and measure allocation behavior on failure. |
| Concurrent queue | C | Use [C1](docs/decisions/0046-fifo-histories.md) for completed-call safety and [C2](docs/decisions/0057-bounded-service.md) for the conditional service bound. Test equal values, missed service and producer-only starvation. |
| [Crash-recoverable log](docs/decisions/0047-prefix-recovery.md) | E | Check the L7 committed prefix after any finite number of interrupted recoveries. Compare durable and visible data after interrupted rollback. Physical durability remains open. |
| Embedded state machine | E1–E4 | Start with reset and repeated-input traces from the [device case study](#embedded-system-case-study). Remove a reset transition and require the trace check to fail. |
| Third-party Rust crate | A, I | Pin a redistributable upstream revision, features, dependencies and target. Check the selected public API from a clean checkout. Report any rewrite as a separate subject. Substitute a faulty dependency and reject the stale proof. Publish excluded and unresolved paths. |

[C4](docs/decisions/0064-fifo-cancellation.md) checks cancellation against supplied FIFO turns. Connecting withdrawals and late replies to a concurrent implementation remains open.

[C5](docs/decisions/0079-queue-publication.md) checks publication and reuse in a one-slot atomic model. Remove either handoff and distinguish stale or overwritten occurrences even when equal values pass FIFO replay. Relating this projection to the full Rust memory model remains open.

The [controlled queue experiment](docs/decisions/0063-observed-queue.md) connects actual Rust responses to C1. Vary invocation, execution and return order separately. Contended mutex operations remain open.

### Performance and tool comparisons

For public CI runs, [measure runner occupancy](docs/decisions/0090-runner-capacity.md) and separate time before job creation, time until start and time in service. [Compare one and two standard runners](docs/decisions/0090-runner-capacity.md#opt-in-scheduling-comparison) on fixed Python tests. Keep these operational measurements separate from offline replay timings.

Use [joint ceilings](docs/decisions/0061-joint-budget.md) to count distinct runs with a latency or CPU miss. Hold each distribution fixed while moving one slow observation to a different run. Require the report to distinguish coincident spikes from separate violations.

Use the [I1 benchmark harness](docs/decisions/0013-replay-measurements.md) for offline replay. Collect [per-attempt measurements](ARCHITECTURE.md#measuring-verification-work) on the current implementation and repeat after changes to the checker or dependency graph. Use the minimum, typical and stressed environments in [qualification](docs/qualification.md#4-reliability-and-performance). Keep [I2](docs/decisions/0014-dependency-scaling.md) as the control for graph size, depth, number of dependents and fraction changed. Repeat these comparisons with real proof graphs and record how they differ from the synthetic workloads. Report median and p95 latency, peak memory, CPU time, proof and stored bytes, replayed work and repair effort. H5 adds inference usage and cost per checked goal.

Track the [seven offline Cargo phases](docs/decisions/0085-offline-cargo-phases.md) separately in I1. Check the command order and staged workspace fingerprint before comparing debug and release costs. Keep corpus comparison independent of timing.

For integration throughput, [count complete 24-hour windows](docs/decisions/0093-throughput-windows.md). Separate landed changes from those with matching CI runs and those whose predecessor had already passed. Workload, failures and gaps in the captured evidence matter when comparing periods.

Start the [comparison experiments](docs/research.md#experiment-record) on the common arithmetic tasks with Verus, Aeneas and Kani. Extend to RefinedRust for the buffer and NVIDIA cuda-oxide for G when the claims overlap. For the device study, compare the interfaces covered by the end-to-end theorem with the [software and hardware case study](docs/research.md#candidate-tools-and-experiments). Record a mismatch in scope when the same theorem cannot be expressed.

Repeat the comparisons when adding a workload or changing a tool version. Publish each pinned tool's results, trust assumptions and supported fraction of the full workload. Include conventional Rust tests as a baseline for detecting known faults. Count proofs, refutations, unresolved goals, unsupported cases, timeouts and execution failures over the full corpus. On independently classified cases, report false admissions and incorrect rejections separately from incomplete checks. Compare cost on matched guarantees and separate observed, bounded and universal results. Limit any improvement claim to the measured scope.

### Research milestone

Aim for a first study that an independent reviewer can reproduce from a clean checkout. Have the reviewer perform three checks before describing the study as independently reproduced.

- Reconstruct one nontrivial Rust workload and its [top-level theorem](ARCHITECTURE.md#reviewing-the-top-level-theorem). Identify the exact proof boundary, assumptions and unverified paths. Replay the working case and the incompatible component experiment.
- Reproduce comparisons with two relevant alternatives. Publish which properties each tool can express and why any results are incomparable. Report the third-party evaluation separately, including unsupported inputs.
- Rebuild the tables from raw observations and explain any disagreement between hosts. Keep failed runs and minimized counterexamples. Include only redistributable inputs and sanitized logs. Withhold claims that the independent run cannot substantiate.

Package the [experiment record](docs/research.md#experiment-record), source and tool pins, reviewed contracts, proof artifacts, exact commands, expected outcomes and raw results together. Use `make check` for the repository baseline and [`make benchmark`](docs/decisions/0013-replay-measurements.md#reproduce-a-run) for measurements. Provide separate instructions for replay without a producer, optional comparison tools and regenerating reports. Preserve the original study when issuing a correction. Research publication leaves all [release gates](docs/qualification.md#4-reliability-and-performance) intact.

### AI-assisted development

Implement the [proposal and repair loop](ARCHITECTURE.md#ai-assisted-development) incrementally. Every phase uses an existing consumer-selected checker. No inference service is required to build or replay the reference examples.

| Phase | Depends on | Deliverable | Completion test |
| --- | --- | --- | --- |
| H1 · Frozen goals | S1 | A common worker interface, fixed goals, bounded attempts and structured diagnostics. Start with a scripted producer. | Disable all producers and replay the exported proofs offline. A candidate changing the goal or adding an axiom fails. |
| H2 · Proof search | H1 | Optional model adapters for lemma discovery, proof construction and repair. Add loop invariant discovery when A supports loops. | Recheck every new lemma and invariant. A timeout cannot close a goal. Bound the cost of the entire retry chain. |
| H3 · Code repair | H2 and S2 | Use validated counterexamples to propose implementations and refactorings. Expose contract suggestions as separate reviewable changes. | Repair the overflowing guard. The old witness remains attached to its original subject. Reject a proposed precondition that removes the failing input. |
| H4 · Incremental maintenance | H3 and S3 | Apply [selective replay](#selective-replay) to proposed repairs. | A changed binding invalidates its mapping. Repaired and independently rebuilt decisions agree under the same approved contract. |
| H5 · Evaluation | H4 | Compare unaided, conventional automated and AI-assisted search on frozen tasks and held-out changes. | Report checked goals over all attempted goals, failures by reason, effort, inference cost, proof size, replay time and repair cost. Retain runs that time out. |

The [H2 repair experiment](docs/decisions/0059-loop-repair.md) changes one A7 provider, discovers a revised invariant and rank from two failed transitions, then rechecks the caller contract offline. It exercises a scripted search over a bounded family. Model adapters and evaluation on held-out changes remain open.

At H1, record human and scripted attempts on frozen goals before adding model adapters. At H2, try proof repair on one changed provider while keeping the caller's contract fixed. At H5, compare single and parallel workers on held-out changes with the same checker, specifications and total resource ceilings. Include coordination, retries, review and integration in elapsed time and record human effort separately. Recheck outputs against the frozen goals with all workers disabled. Repeat stochastic searches and report variability. Require the same decision for the same completed replay across producers. Publish no cost or productivity claim without a measured baseline.

The [H5 accounting experiment](docs/decisions/0077-h5-evaluation-records.md) measures the authored export and scripted retries on known H1 inputs. Human authoring time, parallel workers and a held-out study remain open.

## Layer roadmap

The first release covers [language semantics and functional correctness](ARCHITECTURE.md#verification-layers) for the arithmetic subset. An executable also needs evidence for compilation and linking. Deployment adds the platform assumptions and any other properties the application relies on.

| Layer | Work and prerequisites | First evidence to deliver | Case that must fail |
| --- | --- | --- | --- |
| L1 · Language semantics | S0.1 → S1.1 → S2.1–S2.2, then A | Formal byte semantics and a checked map of source bindings, evaluation order and errors to the model. | Swap the parameters in the map for a noncommutative function. |
| L2 · Memory safety | A after S2 | A slice operation with proved bounds, valid borrows and lifetimes through return and drop. | Read beyond the end of an empty slice. |
| L3 · Unsafe Rust | B after A establishes ownership semantics | A safe buffer API preserving initialization and allocation invariants on normal and exceptional exits. | Publish an element before initialization. |
| L4 · Functional correctness | S0.1 → S1.2–S1.3 → S2.3 | Total correctness of saturation and clamped subtraction for all byte inputs, with separate source mappings. | Return a safe constant or silently shrink the input domain. |
| L5 · Concurrency | C after A defines shared state | [C1](docs/decisions/0046-fifo-histories.md) checks complete FIFO histories under sequential consistency. [C2](docs/decisions/0057-bounded-service.md) bounds the wait for accepted items under explicit service windows. Connect an implementation and establish its scheduler premises. | Accept two successful removals of the same unique item. |
| L6 · Resource correctness | D after S2, F for machine bounds | Derive work and allocation bounds in defined units. Connect stack or time claims to a specific target and calling convention. | Add an allocation on an error path or exceed the declared stack bound. |
| L7 · Temporal correctness | E after A defines state transitions | A log recovers a permitted committed prefix after rollback, interrupted writes and repeated recovery. | Crash a second time during rollback and expose an uncommitted entry. |
| L8 · Compiler correctness | F after S2.2 | Validate one lowering pass for a fixed arithmetic and error model, then compose passes with matching interfaces. | Move a potentially overflowing addition ahead of its guard. |
| L9 · Binary correctness | F after L8 establishes the required pass chain | Link source observations to an identified loaded image, including relocation, entry state and runtime dependencies. | Replace a linked object after verifying intermediate code. |
| L10 · Environmental correctness | G and E1–E4 for the selected platform | Identify the device, OS or bare-metal runtime, driver and external contracts. Document monitored and unobservable assumptions and test withdrawal of eligibility. | Change a launch constraint or expire an observation between admission and use. |

## Embedded system case study

The proposed case study takes the byte meter from the first release onto a single embedded target. Its specification must describe the events visible at the device boundary, including resets, errors and repeated inputs.

The [E1 experiment](docs/decisions/0038-meter-traces.md) checks the complete reply trace for every finite sequence of two-byte frames. A reset omission has a two-frame counterexample. [Stream framing](docs/decisions/0050-meter-stream.md) preserves these replies across all chunk boundaries and reports incomplete final frames. Physical delivery and platform guarantees remain open.

- **E1** · Specify a complete device behavior, including invalid inputs, initialization, repeated events and progress. Map every requirement to a statement and every external dependency to an assumption.
- **E2** · Connect qualified components, state transitions and target compilation through the final image. Check loader, entry state, memory map, runtime calls, interrupt model and I/O mapping. Add only the expansion tracks actually exercised.
- **E3** · Validate the environmental contract and distinguish proved, monitored and trusted premises. Independently reproduce the full proof graph. Inject a failure at each boundary and confirm the claim is withheld or narrowed. Keep the [meter withdrawal and restart checks](docs/decisions/0062-meter-monitor.md) as the abstract per-use regression. Platform evidence remains open.
- **E4** · Publish one end-to-end theorem for the exact platform, loaded image and observable device traces. Include replayable evidence and known limits. Have an independent reviewer replay offline, trace each internal premise to its proof and identify every residual assumption. Omit one E2 link while keeping local proofs intact and confirm the system guarantee is withheld. Repeat on a second unrelated use case before generalizing any interface.

This milestone remains open while a required link is unproved or the assumptions do not justify the claim. Individual source profiles can continue to ship independently.

Track which requirements have independently replayable proofs. List open obligations, trusted dependencies, tool limitations and qualification failures alongside the results.
