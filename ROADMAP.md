# Roadmap

The first release will let a developer check a proof against a Rust function on an offline machine. It will support a small subset of Rust with two worked examples, [saturating addition and clamped subtraction](docs/first-profile.md). The checker will report the properties it established, the assumptions it used and any missing evidence.

The project is in design review. The [repository checks](CONTRIBUTING.md#local-checks) exercise an experimental implementation. The [status inventory](STATUS.md) records qualification separately. A stage owns the first test of each assigned case. Passing one regression does not close the entire case.

Run [continuous experimental validation](ARCHITECTURE.md#continuous-experimental-validation) alongside development. The [research milestone](#research-milestone) asks whether an independent reviewer can reproduce a claim. [S4](#s4--release-qualification) decides which profiles and configurations are ready for production. Each can advance on its own evidence.

## Implementation audit

Read each row within its stated domain. A design lists a requirement. An implementation provides executable code. An experiment records observations. A machine-checked proof establishes only its statement. Rust correspondence also needs a binding to the exact source, configuration and semantics. Consumer replay without the producer differs from a second team reproducing the result on a clean host. Only the [release gates](docs/qualification.md#4-reliability-and-performance) can qualify a declared combination after independent review. Use the [generated status](STATUS.md) to find inventories and measurement commands.

| Area | Evidence in the repository | Limit and next step |
| --- | --- | --- |
| S0 · Records and build | [Two encoders](tests/test_evidence.py) check the v1 vectors. [CI](.github/workflows/ci.yml) provisions tools, then runs the build without network access. | The [portable transport](docs/decisions/0076-portable-bundle-evolution.md) compares migrated v1 candidates against fresh R0 replay. [Local policy migration](docs/decisions/0010-local-trust.md) remains separate. General archive interoperability is open. |
| B1 · Owned elements | [Transfer and cleanup](docs/decisions/0049-owned-buffer.md) preserve the occupied prefix and account for every owner exactly once on normal exit. | A [checked projection](docs/decisions/0126-owner-program.md) covers the safe Rust operations. The original client drops returned owners immediately. A [two-buffer caller](docs/decisions/0155-owner-transfer.md) preserves them across transfers and restores refused moves. Extraction remains trusted. General destructor effects and unwinding remain open. |
| B3, B4 · Partial construction | [Exit accounting](docs/decisions/0069-partial-buffer.md) covers an unpublished or rejected owner, normal cleanup, unwind, abort and unknown exits. | [Guard projection](docs/decisions/0143-guard-cleanup.md) connects Rust declaration order and interrupted construction to the B1 drain, with controlled unwind tests. Panicking destructors and general Rust unwind semantics remain open. |
| X5 · Specification adequacy | [Rejection study](docs/decisions/0123-buffer-adequacy.md) isolates the return and state obligations of a full B2 buffer. [Scanner diagnostics](docs/decisions/0133-scan-adequacy.md) separate prefix loss from a misplaced first fault. | Removing either hides a distinct fault. [Cleanup comparisons](docs/decisions/0157-cleanup-adequacy.md) separate constructor stops, release order and outstanding owners. These diagnostics leave independent reproduction and broader contracts open. |
| B2, D5 · Fixed-capacity buffer | [Initialized storage](docs/decisions/0041-fixed-buffer.md) preserves prior reads and the full state on rejection, with a bound on push sequences. | Rust differential tests and [allocation observations](docs/decisions/0060-buffer-allocation.md) leave a checked source mapping, general memory bounds and unsafe storage open. |
| B6, B7 · By-value foreign calls | [Buffer ABI](docs/decisions/0078-buffer-abi.md) proves the field contract and checks an independently compiled C caller against a Rust provider at two optimization levels. | [Synchronous guards](docs/decisions/0158-buffer-callback.md) validate a nullable callback and a nested read on Linux x86-64 GNU. Data pointers, retained callbacks and unwind contracts remain open. |
| A12 · Result patterns | [Terminal observations](docs/decisions/0121-result-patterns.md) preserve the nested parser’s success position or first failure reason, depth and offset through a checked match projection. | [Terminal records](docs/decisions/0129-terminal-wire.md) round-trip for byte depths and 32-bit input lengths. Extraction and serialization of preceding views remain trusted. |
| A8, A13 · Binary parser | [Immutable views](docs/decisions/0030-length-field.md) give exact payload and remainder bounds. Lean proves the error order and a seven-step work limit. | A [checked expression projection](docs/decisions/0110-checked-slice-projection.md) covers the field body. The [prefix caller](docs/decisions/0162-field-demand.md) requests exactly the missing header or body bytes. Rust extraction and library semantics remain trusted. Lifetimes and native bounds remain open. |
| A14, B2 · Buffered scanning | [Published bytes](docs/decisions/0124-buffered-scanner.md) connect projected pushes, view selection, the field decoder and recursive scanner. Refused suffixes preserve the whole model report. [Partial ingestion](docs/decisions/0167-retry-slice.md) returns the unconsumed offer and a report tied to the updated storage. An [all-or-nothing batch](docs/decisions/0163-whole-append.md) preserves the prior report even with space left. | Safe fixed arrays only. Extraction, compiler behavior and physical resource budgets remain open. |
| A14, D6 · Field sequences | [Nested parsing](docs/decisions/0055-field-sequences.md) proves exact consumption, first-error offsets and a work bound for repeated fields at any finite depth. [Live continuations](docs/decisions/0081-sequence-frames.md) give the exact logical slot threshold for that report, including [published buffer views](docs/decisions/0132-buffered-budget.md). [First refusal](docs/decisions/0154-blocked-descent.md) locates the first child that needs another slot. | [Linked projections](docs/decisions/0119-linked-scanner.md) use the checked field decoder at every call. [Ordered report recovery](docs/decisions/0142-field-wire.md) preserves fields and the terminal at byte depth. The [checked receiver](docs/decisions/0152-bound-payloads.md) compares them with the current source before exposing payloads. The [bounded receiver](docs/decisions/0159-bounded-receiver.md) enforces the continuation budget before packet comparison. [Packet preflight](docs/decisions/0165-decoder-work.md) bounds decoder work by the current source. Extraction fidelity and physical stack use remain open. |
| A9, A11 · Shared views | [Borrowed spans](docs/decisions/0044-shared-views.md) stay readable through other returns. Expired loans cannot revive, and live loans exclude mutation and drop. [Shared-view source correspondence](docs/decisions/0148-shared-view-source-correspondence.md) binds ten operations to parser locations and checks all owner positions after update and reacquisition. | [Scoped reborrowing](docs/decisions/0082-span-reborrow.md) covers one nested path with sequential siblings. A [checked view projection](docs/decisions/0128-view-program.md) relates both paths to the Rust wrapper. The [caller](docs/decisions/0145-reborrow-source-correspondence.md) checks explicit returns at both scope boundaries. Extraction and lifetime inference remain trusted. |
| B5, D5 · Allocation observations | [Allocator callbacks](docs/decisions/0060-buffer-allocation.md) cover byte buffer success, rejection, iteration, indexing and cleanup on ordinary exit and caller unwind. | Finite checks detect temporary allocations. [Rust vector growth](docs/decisions/0139-allocation-generations.md) checks distinct logical handles and stale generations. General memory bounds and an unsafe buffer implementation remain open. |
| A11, C1 · Lifetime across calls | [Helper effects](docs/decisions/0070-helper-lifetime.md) can invalidate a borrowed view or a FIFO head ticket despite dominating acquisition. | Finite schedules make outside interference explicit. Unobserved transitions and general program coverage remain open. |
| S1 · Model | [Lean proofs](lean/ArithmeticProofs.lean) cover both arithmetic models. [Replay tests](lean/ReplayTests.lean) challenge the expected statements and axioms. | Replay runs without the producer but uses the same Lean kernel. Track J evaluates a second kernel separately from the admission rules. |
| S1 · Proof workers | [Scripted assembly](docs/decisions/0032-frozen-goals.md) compares bounded attempts against the same three consumer goals and repeats replay after producer removal. | Both paths share the authored lemmas. Human effort and independent discovery remain unmeasured. |
| S2 · Source | [Preservation](lean/R0.lean) applies to resolved R0 syntax. The [source consumer](lean/SourceReplay.lean) checks exact text against [two reviewed trees](lean/SourceUnits.lean) and derives each [caller guarantee](docs/decisions/0006-source-correspondence.md#reviewing-the-caller-guarantee). | The [driver](tools/native.py), [registry checks](tools/repository.py) and [goal table](lean/ProofReplay.lean) name the examples. [Adding cases](docs/decisions/0007-source-decisions.md#try-a-contract-change) leaves the universal formulas fixed. A1 exercises entry selection separately. |
| S3.1 · Decisions | [Interface tests](tests/test_interface.py) cover pinned plans, partial results and interruptions. [Decision tests](tests/test_evidence.py) cover conflicting findings and attempts to pool targets. | The [Python evaluator](tools/evidence.py) remains trusted. J1 proves invariants of the typed model. |
| S3.2 · Recovery | [Storage tests](tests/test_storage.py) cover killed writers, synchronization failures and named attempts. [Cold replay](tools/native.py) removes the original packet and checks both graphs again. | The reservation survives only while its local marker is retained. [Q14](#selective-replay) compares selective and full replay in one process. Stored replay still checks the entire request. |
| J1 · Admission | [Typed proofs and differential cases](docs/decisions/0011-admission-model.md) check acceptance and precedence. | J2 checks reference equality. The Python implementation still needs a refinement proof. |
| J16 · Proof coverage | [Six views](docs/decisions/0067-proof-coverage.md) trace R0 requirements and two A2 callers to checked roots, bridges and shared premises. | [Composition coverage](docs/decisions/0098-composition-coverage.md) follows distance to three F2 exports and separates the refuted image. [M0 proof graph coverage](docs/decisions/0120-proof-node-coverage.md) checks paths from each terminal node. [Binder coverage](docs/decisions/0156-proof-scope.md) checks every lexical use of a shared variable. Broader profiles and trust changes across revisions remain open. |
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
| J12 · Statement construction | [Projection proofs and planner comparisons](docs/decisions/0031-statement-construction.md) bind the R0 statements and the arithmetic contract to one snapshot. [Cold selection](docs/decisions/0168-cold-selection.md) checks the real plan and all five buffered scanner obligations. | Verify the projection rules against kernel propositions and the concrete decoders. Connect public replay and identity computation to the model, enforce host quotas and check schema validation and non-accepted results. |
| J13 · Object dependency decoding | [Exact decoding and snapshot proofs](docs/decisions/0040-object-decoder.md) recover every ordered use in a development index and source-only I5 mappings. | J14 extends this historical mapping to image imports. Proof imports remain open. Verify the remaining consumer decoders and their relationship to public replay. |
| J14 · Image imports | [Stack descriptor proofs](docs/decisions/0056-image-imports.md) recover the I5 artifact and ordered source uses and bind the image under J8 resolution. | Separate historical profile. Public admission and proof imports remain open. |
| S3.3 · Trust | [Policy tests](tests/test_trust.py) and [recovery](tools/trust_checks.py) exercise Q12, Q16 and Q20 against the [local policy](docs/decisions/0010-local-trust.md). | The consumer must protect its policy directory and clock independently of the evidence store. Only experimental evaluation is supported. |
| J17, Q12, Q14 · Trust paths | [Historical inspection and selective replay](docs/decisions/0068-trust-paths.md) trace both uses of a shared premise through a proof replacement, changed meaning and separate revocation. | The replacement applies to an experimental M0 client. The R0 registry and full public replay remain unchanged. |
| A1 · Entry selection | A [typed inventory](docs/decisions/0012-entry-inventory.md) drives offline source replay for the two arithmetic functions and a strict threshold. | The closed grammar and public R0 scope remain fixed. Imports and calls are excluded. |
| A2 · Direct calls | [Two callers](docs/decisions/0015-shared-contracts.md) share a versioned contract. Replay checks provider replacement, changed imports and rejection of a locally correct but incompatible provider. | One direct tail call to a closed provider. A3 composes these calls under a restricted intermediate contract. |
| A3 · Component composition | [System replay](docs/decisions/0016-component-composition.md) discharges intermediate preconditions, directional compatibility and the external goal for both A2 providers and revisions. The [incompatible import experiment](docs/decisions/0034-incompatible-components.md) checks local results, a reachable failure and the restored F2 image. | One acyclic graph of byte functions. A4 extends extraction to other layouts. |
| A3 · Multi-hop contracts | [Ordered relays](docs/decisions/0058-relay-contracts.md) check provider refinement, intermediate frames and progress across acyclic F2 tables. | Pure binary byte functions. The caller proof starts at the typed table. Recursion remains open. |
| A4 · Rust extraction | [Source discovery](docs/decisions/0019-rust-extraction.md) resolves direct calls and modules into arbitrary ordered byte tables. | The front end remains trusted. A5 extends the signature grammar. |
| A5 · Scalar signatures | [Typed frames](docs/decisions/0020-scalar-signatures.md) check fixed-width integers, booleans and unit across variable-arity calls and returns. | Ordered signatures and value ranges in the interpreter. General source correspondence, aggregates and borrowing remain open. |
| A6 · Guarded returns | [Control flow](docs/decisions/0026-guarded-returns.md) preserves the first return or fault through lowering and direct calls. | The proof starts at the typed table. Mutation, loops and a general Rust correspondence proof remain open. |
| A7 · Terminating loops | [Invariant and rank proofs](docs/decisions/0037-terminating-loops.md) cover a byte state and guarded updates with preserved F3 outcomes. | The reviewed Rust loop bodies project into the certified model. General loop extraction and mutable references remain open. |
| A10 · Mutable leases | [Disjoint mutable spans](docs/decisions/0084-mutable-references.md) permit local writes while preserving other leases and excluding owner-wide updates. [A11 helper replay](docs/decisions/0113-mutable-lifetime-composition.md) checks whether the original lease survives a call under three outside-interference assumptions. [Mixed loan controls](docs/decisions/0114-mixed-loan-exclusion.md) check shared and mutable exclusion and release order for the same owner. [Source correspondence](docs/decisions/0147-mutable-source-correspondence.md) locates eleven operations in the pinned Rust fixture and tests four byte-effect faults that preserve both selection bits. | [Ordered split guards](docs/decisions/0131-mutable-selection.md) select up to two leases. A [whole-span copy](docs/decisions/0160-span-copy.md) preserves the source and all bytes outside the destination, with complete refusal before writing. The mixed caller covers bounded whole-owner borrows. General aliasing, lifetime inference, panic paths, general source correspondence and native qualification remain open. |
| F1 · Checked lowering | [Stack code](docs/decisions/0017-checked-lowering.md) preserves byte results, first faults and traces for the pure grammar. Replay checks the rendered target for every A1 entry. | One structured pass for arithmetic leaves. F2 handles direct calls. |
| F2 · Call lowering | [Ordered tables](docs/decisions/0018-call-lowering.md) preserve every entry and bind both direct callers and the composed result to one module. | Pure binary byte functions. F3 handles the A5 scalar grammar. |
| F3 · Scalar lowering | [Linked stack blocks](docs/decisions/0021-scalar-lowering.md) preserve results, first faults and traces across all A5 signatures. | The proof starts at normalized A5 and ends at the structured target. Native compilation and loaded images remain open. |
| F4 · Register lowering | [A flat register machine](docs/decisions/0036-register-machine.md) preserves observations for F1 programs that fit sixteen byte registers. Replay binds both images per A1 entry. | Forward branches and pure byte functions. Native encoding, linking and loading remain open. |
| F5 · Binary images | [Canonical encoding](docs/decisions/0045-binary-images.md) binds F4 instructions to exact bytes with round-trip, framing and execution proofs. | One abstract image with a single final return and up to 65,535 words. Physical encodings and loaders remain open. |
| F6 · Native instruction subset | [Arithmetic leaves](docs/decisions/0071-native-leaves.md) preserve F5 byte results, faults and caller state in an x86-64 model. Q05 rejects stale bytes before a fresh clobber refutation. | [F9 gather composition](docs/decisions/0130-guarded-gather.md) checks two leaves with a private convention under modeled call guards. The [tiled caller](docs/decisions/0161-tiled-gather.md) preserves peer selection, launch fit and spare rows. No platform ABI or hardware execution evidence. |
| F7, S4 · Relocated calls | [Consumer revalidation](docs/decisions/0095-relocated-leaf-use.md) checks an inert entry vector and withholds a modeled call after load-window withdrawal while retaining historical replay. | The platform observation and Python extraction remain trusted. Real loading and hardware qualification remain open. |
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
| S4.2 · Release | [Qualification reporting](tools/verification.py) returns `INCONCLUSIVE` after replay and lists the outstanding gates. The [Q01 comparison](docs/decisions/0043-reproduction.md) checks two replay reports against independent pins. [Coverage comparisons](docs/decisions/0028-release-coverage.md) check observations against each scope’s complete inventory. | Independent host recovery, observed result validation, measured budgets and independent qualification of a release artifact remain open. |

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

Choose work by the verification obligation it closes. Keep the existing stages, tracks and dependency order. Use this mix across a rolling window of comparable engineering effort. W1–W7 classify effort. For example, work on F7 normally counts toward W3. The [identifier inventory](#identifier-inventory) keeps implementation ownership separate from planning.

| Effort | Primary purpose | Target | Initial units |
| --- | --- | ---: | ---: |
| W1 | Rust semantics and source correspondence | 30% | 6 |
| W2 | End-to-end verification and composition | 20% | 4 |
| W3 | Compiler, native and hardware verification | 15% | 3 |
| W4 | Verifier assurance and production qualification | 15% | 3 |
| W5 | Real-world experiments and comparative research | 10% | 2 |
| W6 | Performance and development infrastructure | 5% | 1 |
| W7 | AI-assisted proof automation | 5% | 1 |

Use twenty units as an initial estimate. Adjust selection for actual effort, technical difficulty, outstanding obligations and prerequisite readiness. Correctness defects, a failing main, verification integrity, soundness, qualification regressions and blocking dependencies take precedence. Never treat these shares as PR quotas, split an implementation to meet a target, delay eligible work or reorder FIFO.

For each candidate, identify the existing obligation, missing or trusted bridge, components it connects, Rust constructs and workloads covered, research or qualification milestone, reusable semantics, current owner and reproducible acceptance test. Check active branches for dependencies and duplicate work. Prefer the largest useful gain among independent, ready changes. Record one primary purpose, optional secondary contributions and actual engineering time when measured. Compare [effort and verified integration](docs/decisions/0109-obligation-priorities.md) separately, with gaps visible. Count [I15 engineering outcomes](docs/decisions/0135-engineering-progress.md) once across contributing PRs and milestones. Use PR size only as a diagnostic. Routine CI, testing, reviews and repairs remain mandatory in every category.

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

S2 establishes Rust-to-model correspondence for each supported profile.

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

The [repository compilation experiment](docs/decisions/0092-incremental-invalidation.md) applies the selector to changing Python source inventories and compares every reused artifact with clean compilation. [Import components](docs/decisions/0107-bounded-import-components.md) let larger inventories fit within the Q14 fact bound. Extending this check to other artifact classes and independently qualifying any substitution for full CI remain open.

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

The [Q14 impact proof](docs/decisions/0108-selective-impact-proof.md) checks which R0 roots a change or revocation reaches in each completed trial. [J18 premise checks](docs/decisions/0134-replay-premises.md) follow the current imports of unselected roots. The [depth proof](docs/decisions/0164-replay-depth.md) excludes cycles in each generation and preserves exact dependency depth on skipped edit paths. Keep the clean traversal and the interrupted run. Completeness of the Python dependency extraction remains a separate obligation.

The [Rust call graph experiment](docs/decisions/0035-call-graph-replay.md) applies the Q14 selector to two A4 closures. It compares selective and full checking after private and shared edits, direct import removal, index loss and stale-image repair. Read the `Graph totals` lines for the cost including recovery and the list of regressions.

### S4 · Release qualification

1. **S4.1 · Support matrix, claim scope and performance budget freeze.** Freeze the exact R0 support matrix and performance budgets. In the [independent release review](docs/qualification.md#1-maturity-and-release-evidence), read the [instantiated theorem](ARCHITECTURE.md#reviewing-the-top-level-theorem) for each function against S0.1. Trace the S1 proofs through S2 correspondence. Use the [Q03, Q04 and Q21 regressions](lean/SourceTests.lean) to challenge weakened guarantees, lost inputs and missing behavior. Publish the language exclusions, remaining trust assumptions and observed failure modes.
2. **S4.2 · Qualification cases, validation gates and independent release evidence review.** Run all applicable [Q01–Q21 cases and release gates](docs/qualification.md) on the release artifacts. Link each case to its exact inputs, expected and observed outcomes, revision, reproduction command and independent review. Record any reviewed scope exclusions. Use the [measured baseline](#performance-and-tool-comparisons) and require clean replay by an independent reviewer.
3. **S4.3 · Installation, migration, rollback, recovery, operating procedures and release evidence publication.** Exercise installation, offline use, update, migration, rollback, incident response and disaster recovery. Publish the versioned evidence, operating guide, limitations and support commitments.
4. **S4.4 · Scoped release authorization, maintenance and suspension.** Authorize only the qualified profile and target combinations. Keep other profiles experimental. A regression can suspend a single combination without expanding trust elsewhere.

S4.1 fixes the R0 profile, inherited M0 claims and each concrete toolchain, environment and target. S4.2 reviews Q01–Q21 and V1–V7 for each such configuration. Retain the original case owners and every approved exclusion. S4.3 tests the operating procedures and publishes the evidence for that same scope. S4.4 requires that reviewed record and can suspend an individual combination. A change to a required input invalidates affected evidence. The [gate names](docs/qualification.md#validation-gate-identifiers) identify requirements only.

Qualification covers only the published subset and configurations. Arbitrary Cargo packages and compiled binaries remain outside the first release.

The [G1 withdrawal experiment](docs/decisions/0073-platform-premise-withdrawal.md) exercises Q13 and Q20 with two exact CPU simulation configurations. Losing one scratch slot withholds the larger simulation while historical replay and the smaller simulation still work. Both configurations retain all release gates.

The [offline S4 comparison](docs/decisions/0104-release-gate-snapshot.md) binds both configurations to a consumer-selected release plan and checks unrelated R0 reports for changes. Independent host replay, hardware observations and release review remain open.

## Expansion tracks

Each extension needs its own semantics, claims, passing and failing examples, replay tests and performance baseline. Qualify extensions independently so a project can adopt one without installing every backend.

| Track | Starts from | First deliverable | Limits to document |
| --- | --- | --- | --- |
| A · Rust semantics and source correspondence | S2 | Extend scalar calls with structured control flow. Prioritize checked length arithmetic, slices, indexing, borrowing and enums for structured parser results. Add loops with invariants and variants, generics and broader module support as workloads require. Compare extraction with Aeneas. | Require exact feature inventory, semantics and correspondence for each extension. |
| B · Unsafe Rust, ownership and interoperability | A's ownership model | Prove a fixed-capacity buffer's safe interface, initialization and drop invariants. Then validate one explicit foreign ABI contract. | Expose allocator, provenance, aliasing, unwinding and foreign assumptions. |
| C · Concurrency and synchronization | A's state semantics | Verify a bounded queue's invariants and linearizability. Introduce weak memory, cancellation and progress separately. | Record scheduler bounds and fairness. Bounded schedules cannot establish unbounded progress. |
| D · Resource correctness | S2 | Prove work and allocation bounds for a fixed-work routine. Extend to stack and deadline claims with target evidence from F. | Validate units and target assumptions separately from measurements. |
| E · Embedded systems, persistence and protocols | A's state semantics | For devices, use E1–E4. For storage, prove E5 recovery of a small append-only log across modeled crashes. Extend through retries, replication and, separately, E8 protocols. | State storage ordering, network and fault assumptions. Check repeated recovery. |
| F · Compiler and binary correctness | S2 | Validate one lowering pass for R0, then one complete path through linking to a fixed ISA and loaded image. Compare verified compilation with per-artifact validation. | Require matching intermediate semantics and a checked observation relation at each step. |
| G · Hardware, devices and environment | F's target model for binary claims | [G1](docs/decisions/0054-workgroup.md) checks indices, barrier participation and launch preconditions for a tiled gather on the CPU. [G2](docs/decisions/0080-gather-numerics.md) checks two byte additions on the gathered neighbour, including overflow stages and wrapping. Connect the model to one GPU kernel and its memory semantics. | Identify trusted driver, compiler and device behavior. Keep CPU replay independent. |
| H · AI-assisted proof automation | S1 | Compare human, automated and optional AI-generated proofs under identical goals, budgets and checker rules. | Use [H5](#ai-assisted-development) for cost and productivity. Reject weaker specifications and extra assumptions. |
| I · Integration, scalability and tooling | S3.1 | Measure replay first. Add the offline Cargo/CI boundary already exercised by the native driver, then [host-independent extraction diagnostics for editors](docs/decisions/0083-editor-diagnostics.md). Optional isolated remote workers, policy distribution and registry mirrors remain later. | Test disconnection, tenant isolation, stale results and local replay without services. |
| J · Verifier assurance | S1 | Start with the [J1 admission model](docs/decisions/0011-admission-model.md). Connect it to the implementation, verify critical graph and policy checks, evaluate independent kernel replay and minimize trusted parsers. | Publish the remaining trust boundary and any common dependencies between checkers. |
| X · Experimental research and validation | [Research milestone](#research-milestone) | Define questions and comparable workloads. Reuse A–J implementations and measurements. | Separate planned work, observations, independent reproduction and publication. |

For E6, [retry one request](docs/decisions/0052-log-retry.md) after publication or a crash without duplicating its slot. Assume [committed-prefix recovery](docs/decisions/0047-prefix-recovery.md), stable slot identity and intact history. For E7, [replica agreement](docs/decisions/0074-replicated-retries.md) covers independent deliveries, restarts and ordered repair under a single writer order. Agreement at equal progress assumes authentic prefixes and commands. Convergence requires publication of every missing slot. [E8 publication](docs/decisions/0136-distributed-protocol-safety.md) checks all supplied committed prefixes and per-slot observations together before returning any restored states. Physical atomic delivery remains open.

### Coverage and native execution milestones

These roadmap priorities are independent of operational urgency or temporary CI repair labels. They order work within the [existing tracks](#expansion-tracks). Start P0 with the current fixtures. Advance each P1 or P2 experiment when its own inputs are available. The [first release](#s4--release-qualification) requires no native correspondence proof or device lab. The case references below extend the [qualification experiments](docs/qualification.md#2-adversarial-qualification-matrix) for applicable profiles and retain their original owners.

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
| G, I | Use the [scalar repeat](docs/decisions/0097-scalar-repeat.md) to compare raw calls. Check [F6 campaign metadata](docs/decisions/0144-independent-target-campaign.md) against both retained streams. Reproduce the target comparison on physical hardware independently of the original run. | Separate hardware from simulation. Keep an unavailable target open. Reproduce a disagreement and withhold the affected qualification until resolved. Repeat on a second target before claiming portability. |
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

Start with the parser and develop the buffer against shared bounds and borrowing rules. Check [nested control effects](docs/decisions/0112-nested-sequence-effects.md) separately from the called decoder. Select a third-party API before tuning the implementation and reserve an unseen revision for evaluation. Record unsupported paths immediately. Use the [layer tests](#layer-roadmap) for initial failures. Start the queue and log when their state models are available.

| Workload | Track | First experiment |
| --- | --- | --- |
| [Binary parser](docs/decisions/0030-length-field.md) | A, D | For a length-prefixed field, prove termination, safe indexing and overflow-free length checks on every admitted slice. Return the specified payload and exact consumed length or the specified error. Reject truncation and length overflow. Test empty inputs, maximum lengths and trailing data. State the work bound in the model's units. |
| [Field sequences](docs/decisions/0055-field-sequences.md) | A, D | Require every nested payload to end exactly at its own boundary. Exercise empty fields, overflow, truncation and errors beyond 65,535 bytes. Reject a lost child fault or an offset reset at a nested boundary. Check [frame transfer](docs/decisions/0169-frame-transfer.md) into a B2 buffer against wrong-slice writes and a lost retry position. |
| [Fixed-capacity buffer](docs/decisions/0041-fixed-buffer.md) | A, B, D | Check [projected access and update expressions](docs/decisions/0111-fixed-buffer-program.md) against safe indexing, initialized elements and the capacity invariant. Compare the [A15 guarded subscript](docs/decisions/0137-fixed-buffer-source-map.md) to visible-slice reads for every model index. Prove that a failed push leaves the full buffer intact. Reuse the contract for the L3 implementation and measure allocation behavior on failure. |
| Concurrent queue | C | Use [C1](docs/decisions/0046-fifo-histories.md) for completed-call safety and [C2](docs/decisions/0057-bounded-service.md) for the conditional service bound. Test equal values, missed service and producer-only starvation. |
| [Crash-recoverable log](docs/decisions/0047-prefix-recovery.md) | E | Check the L7 committed prefix after any finite number of interrupted recoveries. Compare durable and visible data [at every interruption](docs/decisions/0150-recovery-traces.md), including failures concealed by a later successful rollback. Physical durability remains open. |
| Embedded state machine | E1–E4 | Start with reset and repeated-input traces from the [device case study](#embedded-system-case-study). Remove a reset transition and require the trace check to fail. |
| Third-party Rust crate | A, I | Pin a redistributable upstream revision, features, dependencies and target. Check the selected public API from a clean checkout. Report any rewrite as a separate subject. Substitute a faulty dependency and reject the stale proof. Publish excluded and unresolved paths. |

[C4](docs/decisions/0064-fifo-cancellation.md) checks cancellation against supplied FIFO turns. The [controlled worker run](docs/decisions/0105-observed-cancellation.md) now checks withdrawal, late delivery and equal-item histories on the C3 queue. Contended execution and arbitrary schedules remain open.

[C5](docs/decisions/0079-queue-publication.md) checks publication and reuse in a one-slot atomic model. The [source projection](docs/decisions/0138-publication-source-map.md) checks all combinations of the two stores and the shared poll. Remove either handoff and distinguish stale or overwritten occurrences even when equal values pass FIFO replay. Relating this projection to the full Rust memory model remains open.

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

X1 fixes the method. X2 and X3 select real workloads and held-out crates. X4 and X5 evaluate comparisons and specification quality. X6 records independent reproduction. X7 tests scaling. X8 covers publication with reproducible artifacts. Reuse the implementation owners in A–J. No X identifier establishes an experimental result or authorizes external publication.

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

The [H3 guard repair](docs/decisions/0125-guard-repair.md) checks two failing Rust edits, uses their verified inputs to select a safe guard and replays the original caller guarantee with the worker disabled. General refactoring and held-out repair remain open.

[H4 guard maintenance](docs/decisions/0153-guard-maintenance.md) compares selective and full checking on that repair history. Renaming a binding invalidates its source mapping. Changing the proof invalidates both roots. Persistent reuse and generalized repair remain open.

At H1, record human and scripted attempts on frozen goals before adding model adapters. At H2, try proof repair on one changed provider while keeping the caller's contract fixed. At H5, compare single and parallel workers on held-out changes with the same checker, specifications and total resource ceilings. Include coordination, retries, review and integration in elapsed time and record human effort separately. Recheck outputs against the frozen goals with all workers disabled. Repeat stochastic searches and report variability. Require the same decision for the same completed replay across producers. Publish no cost or productivity claim without a measured baseline.

The [H5 accounting experiment](docs/decisions/0077-h5-evaluation-records.md) measures the authored export and scripted retries on known H1 inputs. The [paired H2 calibration](docs/decisions/0106-parallel-goal-accounting.md) measures one and two workers on two known goals with worker-free replay. Human authoring time, stochastic repetitions and a held-out parallel study remain open.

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

The [E1 experiment](docs/decisions/0038-meter-traces.md) checks the complete reply trace for every finite sequence of two-byte frames. A reset omission has a two-frame counterexample. [Stream framing](docs/decisions/0050-meter-stream.md) preserves these replies across all chunk boundaries and reports incomplete final frames. [Modeled E2 arithmetic](docs/decisions/0140-meter-target.md) preserves those replies using checked add and subtract leaves. Physical delivery, a final device image and platform guarantees remain open.

- **E1** · Specify a complete device behavior, including invalid inputs, initialization, repeated events and progress. Map every requirement to a statement and every external dependency to an assumption.
- **E2** · Connect qualified components, state transitions and target compilation through the final image. Check loader, entry state, memory map, runtime calls, interrupt model and I/O mapping. Add only the expansion tracks actually exercised.
- **E3** · Validate the environmental contract and distinguish proved, monitored and trusted premises. Independently reproduce the full proof graph. Inject a failure at each boundary and confirm the claim is withheld or narrowed. Keep the [meter withdrawal and restart checks](docs/decisions/0062-meter-monitor.md) as the abstract per-use regression. Exercise [partial frame withdrawal](docs/decisions/0166-fragment-fence.md) across restarts and generation or slot mismatches. Platform evidence remains open.
- **E4** · Publish one end-to-end theorem for the exact platform, loaded image and observable device traces. Include replayable evidence and known limits. Have an independent reviewer replay offline, trace each internal premise to its proof and identify every residual assumption. Omit one E2 link while keeping local proofs intact and confirm the system guarantee is withheld. Repeat on a second unrelated use case before generalizing any interface.

This milestone remains open while a required link is unproved or the assumptions do not justify the claim. Individual source profiles can continue to ship independently.

Track which requirements have independently replayable proofs. List open obligations, trusted dependencies, tool limitations and qualification failures alongside the results.

## Identifier inventory

Use a milestone for the responsibility being advanced. For example, a parser projection belongs to A13, its indexing rules to A8 and a comparison of parsers to X4. The [track descriptions](#expansion-tracks) own the parent names. A3 includes both composition and multi-hop contracts. E1–E4 address the device case study. E5–E8 cover persistence and protocols only when those capabilities are in scope. G owns reusable target evidence. F6 retains the native leaves. F7 follows their placement and use after loading. B1–B4 include safe fixtures. B5–B8 record distinct storage and foreign boundary obligations. A safe fixture cannot establish an unsafe implementation claim.

The table assigns existing work, including open obligations. Requires lists direct design prerequisites. A dash means no fixed prerequisite or no specific verification layer. Layer links identify subjects of work. They say nothing about completion. Each reference points to scope or evidence, including prerequisites for work still open. Follow the [implementation audit](#implementation-audit), [qualification policy](docs/qualification.md) and [generated index](STATUS.md#identifier-index) for status.

| Milestone | Owner | Responsibility | Requires | Layers | Reference |
| --- | --- | --- | --- | --- | --- |
| `A1` | A | Entry selection | S2 | L1, L4 | [ADR 0012](docs/decisions/0012-entry-inventory.md) |
| `A2` | A | Direct calls | A1 | L1, L4 | [ADR 0015](docs/decisions/0015-shared-contracts.md) |
| `A3` | A | Component composition and multi-hop contracts | A2 | L4 | [ADR 0016](docs/decisions/0016-component-composition.md) |
| `A4` | A | Rust extraction | A1 | L1 | [ADR 0019](docs/decisions/0019-rust-extraction.md) |
| `A5` | A | Scalar signatures | A4 | L1, L4 | [ADR 0020](docs/decisions/0020-scalar-signatures.md) |
| `A6` | A | Guarded returns | A5 | L1, L4 | [ADR 0026](docs/decisions/0026-guarded-returns.md) |
| `A7` | A | Terminating loops | A6 | L1, L4 | [ADR 0037](docs/decisions/0037-terminating-loops.md) |
| `A8` | A | Slices and checked indexing | S2 | L1, L2, L4 | [ADR 0030](docs/decisions/0030-length-field.md) |
| `A9` | A | Shared references and views | A8 | L2 | [ADR 0044](docs/decisions/0044-shared-views.md) |
| `A10` | A | Mutable references and exclusive leases | A8 | L2, L4 | [ADR 0084](docs/decisions/0084-mutable-references.md) |
| `A11` | A | Borrowing, reborrowing and lifetimes | A9 | L2, L4 | [ADR 0082](docs/decisions/0082-span-reborrow.md) |
| `A12` | A | Structured data and pattern matching | A5 | L1, L4 | [ADR 0121](docs/decisions/0121-result-patterns.md) |
| `A13` | A | Parser expression correspondence | A8 | L1, L2, L4 | [ADR 0030](docs/decisions/0030-length-field.md) |
| `A14` | A | Nested field sequences and scanner effects | A8 | L2, L4, L6 | [ADR 0055](docs/decisions/0055-field-sequences.md) |
| `A15` | A | Generalized extraction and supported constructs | A4 | L1 | [ADR 0115](docs/decisions/0115-rust-body-inventory.md) |
| `B1` | B | Ownership transfer and initialized storage | B2 | L2, L4 | [ADR 0049](docs/decisions/0049-owned-buffer.md) |
| `B2` | B | Fixed-capacity storage and safe interface invariants | A8 | L2, L4, L6 | [ADR 0041](docs/decisions/0041-fixed-buffer.md) |
| `B3` | B | Partial construction and initialization | B1 | L2, L4 | [ADR 0069](docs/decisions/0069-partial-buffer.md) |
| `B4` | B | Destruction, cleanup and exceptional exits | B3 | L2, L4 | [ADR 0069](docs/decisions/0069-partial-buffer.md) |
| `B5` | B | Allocation, provenance and aliasing | A10 | L2, L3 | [Extending the Rust subset](ARCHITECTURE.md#extending-the-rust-subset) |
| `B6` | B | Foreign function interfaces | B2 | L3, L4 | [ADR 0078](docs/decisions/0078-buffer-abi.md) |
| `B7` | B | ABI contracts and interoperability | B6 | L3, L9 | [ADR 0078](docs/decisions/0078-buffer-abi.md) |
| `B8` | B | Extended unsafe implementation correspondence | B2, B5 | L3, L4 | [ADR 0141](docs/decisions/0141-unsafe-allocator-correspondence.md) |
| `C1` | C | FIFO histories and linearizability | S2 | L5 | [ADR 0046](docs/decisions/0046-fifo-histories.md) |
| `C2` | C | Bounded service and progress | C1 | L5, L6 | [ADR 0057](docs/decisions/0057-bounded-service.md) |
| `C3` | C | Observed Rust queue execution | C1 | L5 | [ADR 0063](docs/decisions/0063-observed-queue.md) |
| `C4` | C | Cancellation and late replies | C1 | L5 | [ADR 0064](docs/decisions/0064-fifo-cancellation.md) |
| `C5` | C | Atomic publication and slot reuse | C1 | L5 | [ADR 0079](docs/decisions/0079-queue-publication.md) |
| `D1` | D | Resource bounds | F3 | L6 | [ADR 0027](docs/decisions/0027-f3-resources.md) |
| `D2` | D | Peak storage | D1 | L6 | [ADR 0033](docs/decisions/0033-peak-storage.md) |
| `D3` | D | Guarded resource accounting | D1, D2, A6 | L6 | [ADR 0039](docs/decisions/0039-guarded-bounds.md) |
| `D4` | D | Aligned slot arenas | D2 | L6 | [ADR 0053](docs/decisions/0053-slot-arena.md) |
| `D5` | D | Allocation accounting and failure paths | B2 | L6 | [ADR 0060](docs/decisions/0060-buffer-allocation.md) |
| `D6` | D | Stack and live continuation bounds | A14 | L6 | [ADR 0081](docs/decisions/0081-sequence-frames.md) |
| `D7` | D | Physical limits, execution budgets and target evidence | - | L6, L10 | [ADR 0061](docs/decisions/0061-joint-budget.md) |
| `E1` | E | Embedded device behavior specification | - | L4, L7 | [ADR 0038](docs/decisions/0038-meter-traces.md) |
| `E2` | E | Component-to-device implementation correspondence | E1 | L4, L8, L9 | [Embedded system case study](ROADMAP.md#embedded-system-case-study) |
| `E3` | E | Environmental contract validation | E1 | L10 | [ADR 0062](docs/decisions/0062-meter-monitor.md) |
| `E4` | E | End-to-end embedded system theorem | E2, E3 | L4, L7, L9, L10 | [Embedded system case study](ROADMAP.md#embedded-system-case-study) |
| `E5` | E | Persistent storage and crash recovery | - | L7 | [ADR 0047](docs/decisions/0047-prefix-recovery.md) |
| `E6` | E | Retry safety and idempotency | E5 | L7 | [ADR 0052](docs/decisions/0052-log-retry.md) |
| `E7` | E | Replicated state machines | E6 | L7 | [ADR 0074](docs/decisions/0074-replicated-retries.md) |
| `E8` | E | Distributed protocol correctness | - | L5, L7 | [Expansion tracks](ROADMAP.md#expansion-tracks) |
| `F1` | F | Checked lowering | S2 | L8 | [ADR 0017](docs/decisions/0017-checked-lowering.md) |
| `F2` | F | Call lowering | F1, A2 | L8 | [ADR 0018](docs/decisions/0018-call-lowering.md) |
| `F3` | F | Scalar lowering | F2, A5 | L8 | [ADR 0021](docs/decisions/0021-scalar-lowering.md) |
| `F4` | F | Register lowering | F1 | L8 | [ADR 0036](docs/decisions/0036-register-machine.md) |
| `F5` | F | Binary images | F4 | L9 | [ADR 0045](docs/decisions/0045-binary-images.md) |
| `F6` | F | Native instruction subset | F5 | L9 | [ADR 0071](docs/decisions/0071-native-leaves.md) |
| `F7` | F | Objects, relocation, linking, loading and revalidation | F6 | L9 | [ADR 0094](docs/decisions/0094-object-relocation-loading.md) |
| `F8` | F | Calling conventions, platform ABI and runtime | F6 | L9, L10 | [ADR 0116](docs/decisions/0116-f6-calling-convention.md) |
| `F9` | F | Source-to-native composition | F7, F8 | L8, L9 | [ADR 0095](docs/decisions/0095-relocated-leaf-use.md) |
| `G1` | G | Device indexing, barriers and launch conditions | - | L5, L10 | [ADR 0054](docs/decisions/0054-workgroup.md) |
| `G2` | G | Device arithmetic and overflow behavior | G1 | L1, L4, L10 | [ADR 0080](docs/decisions/0080-gather-numerics.md) |
| `G3` | G | Cross-target execution trace comparison | - | L9, L10 | [ADR 0072](docs/decisions/0072-comparable-execution-traces.md) |
| `G4` | G | Platform identity, environmental evidence and physical reproduction | - | L10 | [ADR 0100](docs/decisions/0100-independent-target-evidence.md) |
| `G5` | G | GPU execution and memory semantics | G1 | L5, L10 | [Expansion tracks](ROADMAP.md#expansion-tracks) |
| `H1` | H | Frozen proof goals | S1 | - | [ADR 0032](docs/decisions/0032-frozen-goals.md) |
| `H2` | H | Proof search and discovery | H1 | - | [ADR 0059](docs/decisions/0059-loop-repair.md) |
| `H3` | H | Code repair | H2, S2 | - | [ADR 0125](docs/decisions/0125-guard-repair.md) |
| `H4` | H | Incremental maintenance | H3, S3 | - | [ADR 0153](docs/decisions/0153-guard-maintenance.md) |
| `H5` | H | Evaluation | H4 | - | [ADR 0077](docs/decisions/0077-h5-evaluation-records.md) |
| `I1` | I | Measurement | S3.1 | - | [ADR 0013](docs/decisions/0013-replay-measurements.md) |
| `I2` | I | Dependency scaling | I1 | - | [ADR 0014](docs/decisions/0014-dependency-scaling.md) |
| `I3` | I | Guarantee comparisons | S3.1 | - | [ADR 0008](docs/decisions/0008-offline-interface.md) |
| `I4` | I | Checked comparisons | I3 | - | [ADR 0022](docs/decisions/0022-checked-comparisons.md) |
| `I5` | I | Historical implementation identity | I4, A5, F3 | - | [ADR 0023](docs/decisions/0023-historical-implementations.md) |
| `I6` | I | Implementation conformance | I5 | - | [ADR 0029](docs/decisions/0029-implementation-conformance.md) |
| `I7` | I | Partitioned conformance | I6 | - | [ADR 0051](docs/decisions/0051-domain-partitions.md) |
| `I8` | I | Cargo and offline build integration | S0.3 | - | [ADR 0085](docs/decisions/0085-offline-cargo-phases.md) |
| `I9` | I | Editor diagnostics and developer tooling | A4 | - | [ADR 0083](docs/decisions/0083-editor-diagnostics.md) |
| `I10` | I | Parallel verification, scheduling and runner capacity | I1 | - | [ADR 0090](docs/decisions/0090-runner-capacity.md) |
| `I11` | I | Compilation reuse and artifact equivalence | I1 | - | [ADR 0088](docs/decisions/0088-compiled-restored-equivalence.md) |
| `I12` | I | Predictive integration and dependency-aware preparation | I10 | - | [ADR 0102](docs/decisions/0102-budgeted-preparation.md) |
| `I13` | I | Verified incremental execution | I2 | - | [ADR 0092](docs/decisions/0092-incremental-invalidation.md) |
| `I14` | I | Independent cold replay performance | I1 | - | [ADR 0101](docs/decisions/0101-cold-consumers.md) |
| `I15` | I | Pipeline measurement, throughput and progress reporting | I1 | - | [ADR 0103](docs/decisions/0103-pipeline-latency.md) |
| `I16` | I | Independent review provenance and integration evidence | - | - | [ADR 0091](docs/decisions/0091-independent-review.md) |
| `I17` | I | Recovery and operational scalability | S3 | - | [Build milestones](docs/engineering.md#build-milestones) |
| `J1` | J | Admission | S1 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J2` | J | Reference binding | J1 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J3` | J | Reference decoding | J2 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J4` | J | Reference completeness | J3 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J5` | J | Whole-record binding | J4 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J6` | J | Request binding | J5 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J7` | J | Record identities | J6 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J8` | J | Direct object resolution | J7 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J9` | J | Object dependencies | J8 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J10` | J | Bounded object reads | J9 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J11` | J | Statement binding | J10 | - | [ADR 0011](docs/decisions/0011-admission-model.md) |
| `J12` | J | Statement construction | J11 | - | [ADR 0031](docs/decisions/0031-statement-construction.md) |
| `J13` | J | Object dependency decoding | J9, I5 | - | [ADR 0040](docs/decisions/0040-object-decoder.md) |
| `J14` | J | Image imports | J13 | - | [ADR 0056](docs/decisions/0056-image-imports.md) |
| `J15` | J | Replacement of a trusted implementation step | J1 | - | [ADR 0075](docs/decisions/0075-trust-refinement.md) |
| `J16` | J | Transitive proof coverage | S1 | - | [ADR 0067](docs/decisions/0067-proof-coverage.md) |
| `J17` | J | Trust paths, revocation and dependency invalidation | S3.3 | - | [ADR 0068](docs/decisions/0068-trust-paths.md) |
| `J18` | J | Selective replay assurance | J17 | - | [ADR 0108](docs/decisions/0108-selective-impact-proof.md) |
| `J19` | J | Independent checker and implementation verification | J1 | - | [Checking the admission rules](ARCHITECTURE.md#checking-the-admission-rules) |
| `X1` | X | Experimental methodology and reproducibility | - | - | [Experiment record](docs/research.md#experiment-record) |
| `X2` | X | Real-world Rust workloads | X1 | - | [ADR 0086](docs/decisions/0086-real-workload-records.md) |
| `X3` | X | Third-party crate evaluation | X2 | - | [Workloads beyond arithmetic](ROADMAP.md#workloads-beyond-arithmetic) |
| `X4` | X | Comparative verification benchmarks | X1, I1 | - | [Performance and tool comparisons](ROADMAP.md#performance-and-tool-comparisons) |
| `X5` | X | Counterexamples and specification adequacy | X1 | - | [ADR 0065](docs/decisions/0065-specification-mutations.md) |
| `X6` | X | Independent experimental reproduction | X1 | - | [ADR 0043](docs/decisions/0043-reproduction.md) |
| `X7` | X | Scalability and effectiveness studies | X1, I2 | - | [ADR 0096](docs/decisions/0096-paired-graph.md) |
| `X8` | X | Research publication and reproducible artifacts | X6 | - | [Research milestone](ROADMAP.md#research-milestone) |

M0 and R0 retain the [profile definitions](docs/first-profile.md) and [claim registry](contracts/claims.json). Experimental A profiles never acquire an R number by promotion. Scoped proof suffixes D, T, S, F, E and B keep their existing meanings. For example, `credit.M0.D` is the domain obligation and `credit.R0.B` is the bridge. Use [L1–L10](#layer-roadmap) for layers, [P0–P2](#coverage-and-native-execution-milestones) for roadmap priorities, [S0–S4](#first-release) for delivery, [Q01–Q21 and V1–V7](docs/qualification.md) for cases and validation gates, and [W1–W7](#delivery-order) for work allocation.

### Historical labels

The following complete labels refer to the former overview or audit rows.
Their short letters alone do not carry the more specific meanings. A note
marked **Current cross-reference** in an ADR connects the original decision
to this inventory. It records no change to the original evidence.

| Historical label | Responsibility |
| --- | --- |
| A · Safe Rust | A |
| B · Unsafe and FFI | B |
| C · Concurrency | C |
| D · Resources | D |
| E · Persistence and protocols | E |
| E · Single-writer retries | E6 |
| E · Replicated state machine | E7 |
| F · Compiler and binary | F |
| G · Devices and environment | G |
| H · Proof automation | H |
| I · Integration and scale | I |
| A3 · Component composition | A3 |
| A3 · Multi-hop contracts | A3 |
| D4 · Slot arena | D4 |
| I5 · Historical identity | I5 |
| J · Proof coverage | J16 |
| A, B · Owned elements | B1 |
| A, B · Partial construction | B3, B4 |
| A, B, D · Fixed-capacity buffer | B2, D5 |
| B · By-value foreign calls | B6, B7 |
| A, D · Binary parser | A8, A13 |
| A, D · Field sequences | A14, D6 |
| A · Shared views | A9, A11 |
| B, D · Allocation observations | B5, D5 |
| A, B, C · Lifetime across calls | A11, C1 |
| A · Mutable leases | A10 |
| F, S4 · Relocated calls | F7, S4 |
| Q12, Q14 · Trust paths | J17, Q12, Q14 |
| S4 · Release | S4.2 |

K, N, O, T, U, Y and Z have no top-level assignment. Preserve all earlier reservations, including gaps and retired numbers. Check active branches and open work before adding a genuinely distinct responsibility. Historical abbreviations in the audit and ADRs still refer to the same work. Only the accounting fields accept [legacy effort labels](docs/decisions/0109-obligation-priorities.md#record-observed-effort). Versions, compiler registers, operational stages and benchmark keys keep their exact spelling.
