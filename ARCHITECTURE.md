# Architecture

Linura Verify separates proof generation from proof checking. A producer supplies evidence. The person running the checker supplies the source or artifact to check (the *subject*), the contract it must satisfy and a policy that specifies which assumptions are acceptable. The checker reconstructs the required claims and replays the evidence offline.

A proof may be valid for a model while the corresponding source claim is still open. The [arithmetic example](docs/first-profile.md) shows this distinction. The [admission contract](docs/admission.md) defines the result for each case.

The [identifier inventory](ROADMAP.md#identifier-inventory) maps work to the claims it supports. For example, A8 studies slice bounds at L2. A13 asks whether a parser's source implements its contract. The [prefix consumer](docs/decisions/0162-field-demand.md) links the decoder's error order to the next requested amount. Neither expands the R0 source profile. [Batch append](docs/decisions/0163-whole-append.md) connects B2 storage to the report a scanner receives after refusal. Read the [generated status](STATUS.md#identifier-index) alongside the exact replay result.

## Scope and dependencies

Rust is the first supported language in the design. Other languages and targets can reuse the evidence format and replay protocol. Each needs its own semantics, translation rules and conformance tests.

The prototype uses one Rust workspace. The [Python CLI and library](docs/decisions/0008-offline-interface.md) share one evaluator. A local driver invokes the pinned Rust front end for source checks and a restricted Lean process for proof replay. The [producer runs separately](docs/decisions/0009-local-evidence.md#producer-isolation-and-attempts). Replay needs no producer, network service, privileged daemon, accelerator or sibling repository. This repository owns its fixtures, trust configuration and release process.

The [local trust policy](docs/decisions/0010-local-trust.md) binds experimental evaluation to a consumer-approved plan, checker, validity window and epoch. Historical evidence can supply proof bytes for a fresh check. Restoring a store never installs its trust data.

The [implementation audit](ROADMAP.md#implementation-audit) distinguishes the current experiment from the design below. In the wider design, organizations supply their own policies and deployment rules. Cargo, editor, CI, registry and remote worker integrations use versioned interfaces. Removing these integrations must leave local replay intact.

## Limits of verification

| Objective | Feasibility |
| --- | --- |
| Automatically verify every possible property of every arbitrary Rust program | Mathematically impossible |
| Design a Rust subset in which every accepted program carries proofs of required properties | Possible |
| Build an end-to-end verified production system under explicit assumptions | Possible in principle, extremely challenging at scale |

The halting problem prevents a universal, always-terminating, sound and complete automatic verifier for arbitrary programs. Increasing the token budget cannot eliminate that limitation.

However, we can require that programs carry sufficient evidence before they are accepted.

The checker can return `INCONCLUSIVE` for a correct program. A missing proof leaves a question open. Refuting the claim requires a validated counterexample under the same assumptions.

## Claims and assumptions

For a subject `s`, semantics `M`, assumptions `A` and property `P`, the basic safety claim is

```text
for every modeled environment e, input x and trace t,
  A(x, e) and t in Behaviors(M, s, x, e)
  imply P(x, t).
```

This is a statement over every modeled behavior. It can hold vacuously when the assumptions are contradictory or the model has no behaviors. Require a satisfiable domain and coverage of all admitted inputs. Total correctness additionally requires defined execution and a termination argument for each input. Reactive systems instead specify progress events, fairness and an explicit model of scheduling or failures. Relational properties such as noninterference quantify over related executions and require a separate theorem shape.

A **profile** fixes the supported constructs, semantics, mandatory claims, permitted proof methods, target coverage, trust budget and qualification cases. A **policy** selects an approved profile revision and may tighten it. Dropping a required property creates a different profile. The submitting worker cannot choose either minimum.

A **claim** is a typed proposition about one subject. The consumer reconstructs its statement from approved inputs. The individual theorem, its dependencies, and the justification connecting it to the requested subject must all check. A theorem about a model is useful even when that connection remains open. Report it at model scope.

### Reviewing the top-level theorem

Start each profile review with the guarantee a caller needs. For each requested target, use the approved contract and plan to show the exact theorem beside a short reading in terms of inputs, observable behavior, failures and progress. Expand definitions and imports on demand, all the way to the [trusted computing base](#trusted-computing-base). Keep bounds, residual assumptions and exclusions visible even in the short reading. The formal statement governs replay.

For example, [`credit`](docs/first-profile.md#saturating-addition) must return the smaller of 255 and the mathematical sum, without errors or external effects, for every byte pair under R0 with adequate resources. The [constant 255 implementation](examples/check_design.py) stays in range but fails at `(0, 0)`. The generic [`R0.compose`](lean/SourceClaims.lean) takes the specification as a parameter. Follow `Fixtures.credit` from the [consumer's goal table](lean/ProofReplay.lean) through [source replay](lean/SourceReplay.lean) to the [instantiated theorem](lean/SourceBridge.lean). The guarantee stops at the interpreted source.

Have the requirement owner and an independent reviewer read the instantiated statement together. Ask which unwanted behavior it still permits and which valid inputs it rules out. Record the answers, witnesses and unresolved questions in the existing review record. Simplify opaque definitions without weakening the claim. Line and path coverage cannot settle whether the requirement is right.

## Data flow and trust boundaries

```mermaid
flowchart TD
    R["Reviewed requirements and policy"] --> G["Derive mandatory claims"]
    S["Frozen subject and build inputs"] --> G
    G --> W["Isolated proof search"]
    W --> E["Candidate evidence bundle"]
    G --> C["Independent replay and coverage checks"]
    E --> C
    T["Local trust roots and revocations"] --> C
    C --> D["Scoped decision and reasons"]
    D --> O["Optional deployment checks"]
```

| Boundary | Responsibility | Failure behavior |
| --- | --- | --- |
| Intake | Resolve entry points, configuration, source and generated inputs into an immutable inventory. | Reject ambiguous identities. Record unavailable inputs. |
| Specification | Validate types, domain, allowed effects, failure modes and requirement links. | Stop on inconsistent scope or unapproved changes. |
| Semantics and coverage | Classify every reachable construct, instantiate generics, enumerate effects and derive the required claim graph. | Reject unsupported reachable behavior or an unresolved call target in a closed profile. |
| Search | Schedule theorem provers, model checkers, analyzers, humans or optional AI under budgets. | Return candidates or diagnostics. Workers have no decision privilege. |
| Replay | Reconstruct propositions, check proofs, inspect transitive assumptions and validate all composition edges. | Refuse admission on any missing edge or unsupported rule. |
| Policy and reporting | Compare evidence with the consumer's policy, scope, trust snapshot and target. | Return a structured result with per-claim reasons. |
| Deployment | Bind artifact identity and check observable environmental predicates. | Withhold activation or follow the consumer's safe response on drift. |

### Trusted computing base

For each claim list everything whose incorrect behavior could make a false claim pass. Include parsers, obligation generation, model definitions, bridge validators, proof kernels, configuration and policy evaluation, and the platform that executes them. Record translation, libraries, solver, compiler, linker, runtime, OS and hardware assumptions where relevant. Classify each dependency as proved, independently checked, explicitly trusted, or outside the claim with a justification. An unchecked dependency that affects the claim cannot be placed outside it.

The initial model profile trusts the reviewed domain and model, a pinned Lean kernel with a declared foundational axiom set, statement reconstruction and the replay host. Source claims add a source semantics and correspondence check. An ordinary compiler introduces a further trust dependency for executable use. A reproducible build establishes artifact identity, never semantic equivalence by itself.

Keep search outside the checker and replay declarations in a clean environment. To retire a trust assumption, trace every affected root to the proof or independent check that replaces it. Include the replacement's own dependencies. A checked translation may remove the translator from the trusted base while retaining a decoder and kernel. A shared front end remains a common assumption even when two checkers agree. Keep the original dependency visible wherever a path still relies on it.

### Auditing trust across revisions

For J17, derive the transitive axioms for each requested root from replay and join them with the consumer's inventory of translations, checkers and environmental premises. A kernel dependency list alone cannot reveal a trusted parser or a shared test oracle. Keep the path from each use to its discharge, explicit trust decision or unresolved premise. Report missing inventory separately from an empty one.

Use `explain` to show these paths, including dependencies shared by supposedly independent checks. In `diff`, compare premise definitions, scopes and validity under both trust snapshots, even when identifiers match. Trace additions, stronger requirements, revocations and replacements through [both dependency graphs](#reusing-evidence-across-changes). A discharge on one path leaves any other use visible. Recheck affected roots under current policy before reuse.

The [R0 trust inspection](docs/decisions/0068-trust-paths.md) follows every recorded projection use and reports transitive axioms at the joint root. Optional policy snapshots expose revocation and validity changes without issuing a new decision. In a separate Q14 trial one arithmetic client derives its bound from a checked functional proof while the other still trusts that bound.

### Auditing proof coverage

For J16, reconcile the [layer inventory](#layer-coverage) with the replay graph in both directions. From each required behavior, find its exact proposition and evidence. From each claimed proof, identify which requirement it discharges and where its guarantee ends. Mentioning a function in a hypothesis proves nothing about its result. Within each M0 term, [scope coverage](docs/decisions/0156-proof-scope.md) requires every use of a bound variable to have enough enclosing binders.

| View | Compare for each entry and configuration |
| --- | --- |
| Implementation | Discovered bodies, operations and exit paths against their interpretation or checked exclusion. |
| Specification | Reviewed requirements against formal clauses and mandatory domains. |
| Behavior | Required outcomes, effects and progress against the conclusions that constrain them. |
| Proof | Required roots and premises against independently replayed evidence. |
| Correspondence | Each representation change against the checked relation for the requested observation. |
| Trust | Each remaining premise against its [authorization and validity](#auditing-trust-across-revisions). |

Derive these views from the same plan. Count shared obligations once per scope and retain every use. Show the expected inventory, matched items, gaps and justified exclusions separately for each view. Never average them into a score. Apply the [existing decision procedure](docs/admission.md#3-decision-procedure) to the underlying findings. Reports cannot authorize a claim.

The [first coverage reports](docs/decisions/0067-proof-coverage.md) trace R0 projections and the two A2 callers in each provider configuration. Every obligation links back to its uses. Removing the shared import exposes both caller gaps even though both caller names remain present.

The [composition report](docs/decisions/0098-composition-coverage.md) binds the two A2 callers to a checked refinement and wiring argument. The three F2 export projections depend on one exact compiled image. The rerouted image has a separate checked counterexample.

### Checking the admission rules

The [Lean composition theorem](lean/SourceClaims.lean) connects a source mapping and a model proof. The [Python decision procedure](tools/evidence.py) checks how findings cover a request. The [J1 model](docs/decisions/0011-admission-model.md) proves coverage, dependency descent, evidence eligibility and precedence for typed inputs in Lean.

The [J2 reference checks](docs/decisions/0011-admission-model.md#j2-reference-binding) compare all four fields of a content reference, including the declared length. The [J3 decoder](docs/decisions/0011-admission-model.md#j3-bounded-reference-decoding) checks the bytes of individual references. [J4](docs/decisions/0011-admission-model.md#j4-reference-completeness) proves it recovers every permitted canonical reference and characterizes acceptance across all six links.

[J5](docs/decisions/0011-admission-model.md#j5-whole-record-binding) binds those links to the complete graph, bundle and accepted decision by reconstructing their bytes from the typed rows and consumer context. [J6](docs/decisions/0011-admission-model.md#j6-request-binding) checks the request bytes and connects the named targets and profile claims to proved rows. [J7](docs/decisions/0011-admission-model.md#j7-record-identities) constructs the four record references from the framed bytes with a consumer-supplied digest function.

[J8](docs/decisions/0011-admission-model.md#j8-direct-object-resolution) checks that the local bytes account for every direct external reference, with one binding per identity. [J9](docs/decisions/0011-admission-model.md#j9-object-dependencies) extends that check to every dependency reachable through a consumer-supplied decoder. [J10](docs/decisions/0011-admission-model.md#j10-bounded-object-reads) checks the declared inventory budget before reading external objects and connects the returned bytes to J9.

[J11](docs/decisions/0011-admission-model.md#j11-statement-binding) checks the statements in that snapshot against a separate consumer plan for the exact request. It compares each target, claim, assumption list, premise list and statement byte string in order.

[J12](docs/decisions/0031-statement-construction.md) reconstructs that selection for arithmetic R0 from a typed request, branch witnesses and cases. It compares the canonical contract with the object in the same snapshot. The [trust comparison](docs/decisions/0031-statement-construction.md#comparing-trust-for-the-same-roots) keeps the projection rules and their relationship to the checked theorem explicit. Public replay still uses the Python planner. The [J12 cold consumer](docs/decisions/0168-cold-selection.md) reconstructs arithmetic statement bytes and separately checks the complete buffered scanner selection. Both use a fresh interpreter after the producer exits.

[J13](docs/decisions/0040-object-decoder.md) derives configuration and source-only implementation imports from canonical object bytes in a development profile. The proof connects each use, including repeated uses of a shared file, to J9 and the J10 snapshot. The consumer still has to establish completeness for other decoders and check what the objects mean. The [admission contract](docs/admission.md#3-decision-procedure) also covers the decoder, kernel and policy checks that supply those inputs.

[J14](docs/decisions/0056-image-imports.md) decodes the I5 stack variant separately. Its first dependency is an artifact. Resolution binds the bytes while historical replay checks the program.

- **Coverage.** Given valid kernel findings, prove that `ACCEPTED` implies a nonempty set of required roots for every requested target. Each root, bridge and transitive premise must have matching evidence under the approved semantics and assumptions. A fact from another subject needs a checked bridge. No import can justify itself.
- **Policy.** Prove that each accepted finding binds to the submitted evidence and an eligible checker. A missing premise, a revoked dependency or a conflict precludes acceptance. Prove the specified disposition precedence for mixed failures.
- **Decoding.** Prove separately that decoding preserves the identities and meaning of valid records and that malformed bytes cannot lead to acceptance.

Run the [existing vectors](contracts/vectors/README.md) and mutations through the model and the implementation. Compare dispositions and reasons, minimize disagreements and keep the failing inputs. Keep the decoder and decision code in the trusted base until a checked refinement connects them to the model. Replaying with a second kernel addresses a different risk. Both kernels can still share a faulty statement generator.

[J15](docs/decisions/0075-trust-refinement.md) checks a replacement for one disposition step. The kernel checks the exact table against J1 priority. A separate bounded comparison exercises Python on the same inputs. A second client still trusts the original Python step, and public admission remains unchanged.

## Specifications and change control

Maintain stable requirement IDs linked to a controlled specification revision, positive and negative examples, owner, review record, formal clauses and produced obligations. Specify preconditions, return values, permitted mutations, exceptional exits and progress. For systems include allowed traces, external calls, persistence ordering, failure injection points and recovery.

Give each shared interface one authoritative definition per revision in the consumer's versioned contract inventory. Pin its definitions, imports and semantics with the [existing content references](docs/evidence-format.md#content-references). Resolve both sides offline. If revisions differ, require a [checked compatibility proof](#compilation-and-composition) for the intended use. A worker's private model is a proposal. Preserve old revisions for replay and follow [reverse dependencies](#reusing-evidence-across-changes) when a shared definition changes, even if its name and printed signature survive.

Before proof search, check satisfiability where decidable, require witnesses for mandatory cases, and test a deliberately wrong implementation. A witness establishes nonemptiness only. Review missing behaviors separately. For example, a contract constraining only successful responses can admit a service that always returns an error.

Treat contract edits separately from proof repairs. Flag narrowed preconditions, enlarged allowed outcomes, added axioms, erased obligations, smaller bounds, new trusted dependencies and changed build coverage. Require explicit review of these changes. Where feasible prove that prior client assumptions still suffice and that new guarantees imply the old ones. Otherwise issue a new contract revision and invalidate affected decisions. The reviewer must approve any change to the target separately from the proof.

### Testing specification adequacy

The [X5 arithmetic and parser experiment](docs/decisions/0065-specification-mutations.md) tests fixed candidates before and after restoring a missing clause. The [buffer comparison](docs/decisions/0123-buffer-adequacy.md) separates state preservation from rejected-value correctness. It compares each failed push with the state immediately before that attempt. The [cleanup study](docs/decisions/0157-cleanup-adequacy.md) tests whether matching event counts can hide reordered cleanup or abort obligations.

Derive positive and negative cases from the reviewed requirement wherever possible. For progress properties, specify the required reasoning about complete executions. Where feasible, check that the assumptions admit the example, the clause can apply and the contract excludes the forbidden observation. Include errors, effects and progress when required. An unreachable antecedent can hide a missing guarantee even on a nonempty domain.

Run two experiments separately. Hold the contract fixed and vary the implementation. Then hold the examples fixed and weaken one clause at a time. For example, remove the parser's obligation to succeed on a well-formed field. An implementation that always returns an error may now satisfy every remaining bound. Record the distinguishing input and the missing obligation.

Classify each change as detected, equivalent under a checked argument, surviving the checks, or unresolved with a reason. Keep unsupported cases and budget exhaustion visible. Review survivors against the original requirement before promotion. A surviving change alone neither refutes a theorem nor establishes equivalence.

## AI-assisted development

A developer can use AI to draft specifications and Rust code, find loop invariants and lemmas, repair proofs, analyze counterexamples or update proofs after a refactor. Human reviewers approve the specification. Only the consumer's checker decides whether the submitted evidence proves the approved claims.

This diagram follows a change from requirements through deployment. The first release stops at the verified Rust source. The compilation and runtime steps are [longer-term work](ROADMAP.md#embedded-system-case-study).

```mermaid
flowchart TD
    A["Human requirements"] --> B["Formal specification"]
    B --> C["AI-generated Rust"]
    C --> D["Proof obligations"]
    D --> E["AI proof search"]
    E --> F["Deterministic proof checker"]
    F -->|Rejected| E
    F -->|Accepted| G["Verified Rust implementation"]
    G --> H["Verified compilation or translation validation"]
    H --> I["Executable and verification evidence"]
    I --> J["Runtime assumption monitoring"]
```

[H1](docs/decisions/0032-frozen-goals.md) exercises the retry rule on closed M0 terms. The consumer fixes the model and statements before search and rechecks every candidate from scratch. Only a packet crosses from the restricted producer to replay.

[H2](docs/decisions/0059-loop-repair.md) changes the step of an A7 loop while keeping the caller's inputs, endpoint and update budget fixed. The worker proposes an invariant and a rank. The consumer proves why a hint fails or checks a certificate and the full caller goal. A final producer-free check shares the search deadline.

The retry arrow covers a failed proof attempt under a fixed goal. If the search runs out of time, the goal stays open. A confirmed counterexample ends the search for that implementation. A code change creates a new verification request.

[A7 loop certificates](docs/decisions/0037-terminating-loops.md) use the same principle for invariants. A candidate must cover every initial state, preserve the invariant during updates, establish the exit condition and strictly decrease a natural rank. A timeout or exhausted simulation supplies none of those proofs.

The worker receives a fixed request, an isolated working copy and a resource budget. It can return patches, proof candidates and diagnostics. It has no write access to the approved specification, policy, dependencies or checker.

Apply the same separation when developing the verifier. Use [workload failures](#continuous-experimental-validation) to propose reusable language rules, extraction changes, preservation proofs and conformance tests. Give parallel workers independent obligations from the same approved plan. Reconcile changes to shared definitions before integrating their results. A worker cannot approve its own changes to semantics, tests or the trusted base. Review checker changes independently and replay affected claims under the new checker identity.

| Proposal or finding | Next action | What can be reused |
| --- | --- | --- |
| Proof, lemma or invariant under the same contract | Recheck the proof in a clean environment. Require the invariant itself to be established. | Checked facts with unchanged statements and dependencies. |
| Failed proof tactic | Return a diagnostic to search if the budget permits. Preserve the open obligation. | The original plan, provided the subject is unchanged. |
| Counterexample | Validate the inputs and trace under the requested semantics. Retain a confirmed failure against that subject, even after a repair. | The witness as a regression case for a new subject. |
| Code or build change | Recompute the subject, reachability, affected claims and correspondence before accepting any repair. | Only facts whose full semantic dependencies still match. |
| Contract or assumption change | Route the diff to the specification owner. A newly approved revision creates a distinct request. | Prior evidence only through checked compatibility or identical obligations. |
| Policy, trust or checker change | Resolve the consumer's current approved configuration and repeat admission. | Candidate proof bytes may be resubmitted. Old decisions confer no authority. |

Separate a failed search attempt from a submitted invalid bundle. A tactic can fail many times without refuting a theorem. A forged or malformed proof presented as evidence yields `INVALID` for that submission. Quarantine contradictions and stop automatic retries on the affected claim. A new run cannot erase earlier evidence of a conflict.

Bound attempts, elapsed time, CPU, memory, emitted bytes and optional inference spend per request, including retries across workers. Record budget consumption and parent attempt IDs separately from the checker's semantic inputs. Keep sensitive prompts and source local by default. A producer outage can delay search but cannot prevent replay of a complete self-contained bundle.

## Verification layers

A layer identifies a kind of claim. An unsafe concurrent queue, for instance, needs proofs about memory access, the safe interface it exposes and the behavior of concurrent operations. The [roadmap](ROADMAP.md#layer-roadmap) gives each layer a first implementation target and a failure case.

| Layer | Verification objective | Required details |
| --- | --- | --- |
| L1 · Language semantics | Define how each supported Rust construct executes. | Edition, target layout, feature resolution, conditional compilation, macro expansion, generated files, monomorphization and panic strategy. |
| L2 · Memory safety | Establish that references and memory accesses remain valid throughout execution. | Ownership, moves, borrowing, lifetimes, drop order, initialization, valid values, allocation identity and trusted library contracts. |
| L3 · Unsafe Rust | Show that every permitted client of a safe API preserves the invariants of its unsafe implementation. | Pointer provenance, aliasing, alignment, layout, deallocation and cleanup on failure. Foreign calls also require ABI, ownership transfer, callback and unwinding rules. |
| L4 · Functional correctness | Prove the implementation satisfies the contract for every admitted input. | Bit widths, overflow, casts, division, indexing, panics, termination and effects. Floating point needs explicit rounding, exceptional value and target rules. [G2](docs/decisions/0080-gather-numerics.md) checks per-lane byte arithmetic and a whole-launch overflow criterion after a successful G1 gather. [F9](docs/decisions/0161-tiled-gather.md) connects the caller to the guarded private leaves. |
| L5 · Concurrency | Prove race freedom, synchronization, atomicity and the requested progress guarantees. | Memory ordering, interference, cancellation, linearization points, fairness and scheduling. A race-free program can still deadlock. [C1](docs/decisions/0046-fifo-histories.md) checks complete FIFO histories under sequential consistency. [C2](docs/decisions/0057-bounded-service.md) bounds the wait for an accepted item when every sliding window of k future ticks includes service. |
| L6 · Resource correctness | Bound memory use, stack depth, allocations, work and execution time where supported. | Cost units, allocator, contention, preemption and platform assumptions. A latency percentile cannot establish a worst-case deadline. |
| L7 · Temporal correctness | Prove state transitions, rollback, crash consistency and recovery. | Durable writes, torn records, restarts, duplicate messages, reordering, partitions and clocks. Safety and progress need separate arguments. |
| L8 · Compiler correctness | Show that each transformation preserves the behavior required by the specification. | Source and intermediate semantics, optimizations, errors and the observations each pass preserves. |
| L9 · Binary correctness | Connect the verified source to the machine code that will run. | Object files, linker, relocation, loaded image, entry state, instruction set and runtime dependencies. |
| L10 · Environmental correctness | Establish the conditions under which the system claim holds. | Hardware, OS, drivers, external calls, side effects and observable events. Identify every assumption that remains trusted. [G1](docs/decisions/0054-workgroup.md) checks abstract launch and barrier rules on the CPU. Device correspondence remains open. |

### Layer coverage

For each subject, entry point and configuration, the checker determines which layers apply. It derives the following fields from the approved request.

| Field | Rule |
| --- | --- |
| Applicability | Identify the requested property or reachable feature that requires the layer. Justify exclusions with a checked scope boundary or a feature restriction. Unknown reachability leaves a gap. |
| Obligations | Identify every required proposition, dependency, bridge and the observation it preserves. Shared obligations have one identity and may support multiple layers. |
| Assumptions | Identify each premise, its owner, allowed use, validity interval and how the caller discharges or explicitly trusts it. |
| Result | Link checked evidence or record a specific reason the obligation remains open, unsupported, invalid or refuted. Report exclusions separately from successes. |

No producer may mark an obligation inapplicable. A theorem may depend on approved assumptions. The checker cannot accept a required conclusion as an assumption.

For the first source profile, L1 supplies byte semantics and the source mapping. L4 supplies the saturation and subtraction contracts. The grammar excludes references, unsafe code, concurrency and persistent effects. The checker must establish those exclusions for this input. The result assumes adequate execution resources and makes no L6 bound or L8–L10 execution claim. Adding a foreign call puts the function outside this profile even if sample outputs stay the same.

The [owned buffer](docs/decisions/0049-owned-buffer.md) tracks an individual owner in each occupied slot. Push and pop transfer ownership. On a normal return, the buffer drops only the elements it still holds. The proof accounts separately for values returned to the caller, including a rejected push at capacity zero. [Two-buffer transfers](docs/decisions/0155-owner-transfer.md) carry a returned owner into a second store or restore its original position on rejection.

The [B3 partial construction model](docs/decisions/0069-partial-buffer.md) distinguishes a pending local, owners transferred into slots and constructors that never ran. Return and modeled unwind release the local before draining the buffer. Abort leaves all live obligations outstanding. An unknown exit withholds the cleanup claim.

The [B2 fixed-capacity buffer](docs/decisions/0041-fixed-buffer.md) separates initialized backing storage from the prefix visible to readers. A successful push publishes one new slot. Failure preserves the entire buffer, including the previous values and length. The model proves per-operation and sequence work bounds. The safe Rust fixture tests the same contract without extending the public source grammar. The [A14 transfer caller](docs/decisions/0169-frame-transfer.md) validates a nested payload before appending it and advances its borrowed cursor only after success. Both arguments retain their prior state on a normal refusal.

The [B7 by-value ABI experiment](docs/decisions/0078-buffer-abi.md) proves field-level results for read and push and checks one C caller against a Rust export. All bytes have valid representations. Status and length are checked as data. The [guarded push](docs/decisions/0158-buffer-callback.md) records callback dispatch, the offered prefix, a nested read and the decision before publication. A correct reply can conceal duplicate calls or leaked spare bytes. The general correspondence from the model to a linked image remains open.

The [A8 binary parser experiment](docs/decisions/0030-length-field.md) addresses L2 indexing, L4 results and L6 work over immutable slices. A view carries an offset and a length with a proof that its end lies inside the supplied slice. Reading a view preserves the corresponding original bytes. Rust allocation identity, borrow lifetimes and drop behavior remain separate obligations.

[A14 field sequences](docs/decisions/0055-field-sequences.md) reuse those views to parse an entire input and each nested payload. The model proves progress even on empty fields, maps every header to the original bytes and reports the first failing field before examining later siblings. Its work measure counts end checks and single-field trace events. [Projected scanner effects](docs/decisions/0112-nested-sequence-effects.md) preserve this report at every fuel setting under the single-field decoder premise. The source mapping and library behavior remain trusted. The [A14 checked receiver](docs/decisions/0152-bound-payloads.md) decodes one complete packet and rescans the current slice. Only an exact match returns current borrowed views. Matching metadata alone cannot identify earlier payload contents. The [D6 continuation bound](docs/decisions/0081-sequence-frames.md) separately counts saved parent suffixes and restores each slot before a sibling begins. [Bounded diagnosis](docs/decisions/0154-blocked-descent.md) returns the first blocked header and the slot count needed to enter its child. The [bounded packet reader](docs/decisions/0159-bounded-receiver.md) uses this traversal to withhold views at a blocked descent. A sufficient budget permits comparison with exactly one record, including the prefix of a matching failure. [Width inversion](docs/decisions/0165-decoder-work.md) shows that a record of any other length can be rejected before decoding, preserving both success and failure reports.

[Partial ingestion](docs/decisions/0167-retry-slice.md) checks the loop around B2 push and the nested parser call together. The scan sees the old bytes followed by the accepted prefix. Its views borrow the updated buffer while the retry slice borrows the original offer. The two lifetimes remain distinct even when the report describes a syntax error.

The [A9 shared view model](docs/decisions/0044-shared-views.md) checks owner identity and lifetime across multiple bounded subviews. A returned loan stays expired through subsequent state changes. The model reserves update and drop for a live owner with no outstanding views. Separate compiler controls exercise the corresponding Rust lifetime restrictions. [A11 scoped reborrowing](docs/decisions/0082-span-reborrow.md) adds a nested path with parent-relative offsets and child-first returns over the same loan registry.

The [A10 mutable lease model](docs/decisions/0084-mutable-references.md) checks disjointness against a single owner registry before allowing writes. Even an empty lease excludes owner update and close. A separate safe Rust comparison uses checked ranges and a split at a validated index. The [whole-span copy](docs/decisions/0160-span-copy.md) requires both grants and equal lengths before writing. Separation preserves each live source read across earlier writes.

The [D5 allocation experiment](docs/decisions/0060-buffer-allocation.md) observes the fixed byte buffer in a separate Rust executable. It measures global allocator requests and releases around each operation, including cleanup during a caller unwind. Deliberate temporary allocations test visibility even when the array address, prefix and return values stay unchanged. These observations leave general L3 safety and L6 memory bounds open.

The [A11 helper lifetime experiment](docs/decisions/0070-helper-lifetime.md) checks the original view or FIFO ticket at use after a call. It distinguishes structural dominance, applicability of the interference assumption and a reachable violation. A helper can release a resource even when outside actors must preserve it.

### Extending the Rust subset

The [first profile](docs/first-profile.md) covers a small arithmetic language. Each new feature needs a syntax and behavior definition, a mapping from actual inputs, proof rules, negative examples, source locations for diagnostics, independent replay and performance measurements.

Use a typed representation for claims and interfaces. Preserve backend-specific terms and semantics alongside it. Rust MIR is a possible extraction point. A parser or MIR exporter gets no automatic authority to define what the original Rust meant. Resolve unsupported macros, build scripts, native libraries, dynamic dispatch or dependencies conservatively. A changed feature combination is a distinct subject unless a checked family theorem covers it.

The [A1 experiment](docs/decisions/0012-entry-inventory.md) derives the driver's entries and the replay checker's goals from one versioned, consumer-approved inventory. It checks closed functions under the existing grammar. [A2](docs/decisions/0015-shared-contracts.md) composes one direct call with a closed provider under a versioned contract and rechecks both callers on replacement. The public R0 profile retains its two fixed entries.

Before exposing broader source selection to callers, make the requested scope and inventory revision explicit in the public protocol. Extend the [registry](contracts/claims.json) and [planner](tools/source_decision.py) to bind each exact source unit and configuration to a typed contract, domain, effects, witnesses and correspondence obligations. The consumer resolves declarations and imports, checks the inventory against the requested scope and derives the graph. Reject ambiguous names, missing entries and unclassified reachable behavior. Keep the [exact R0 mapping](docs/decisions/0006-source-correspondence.md) as a regression fixture.

The [paired scalar corpus](docs/decisions/0048-scalar-pairs.md) compares equivalent expressions and early returns with separately specified instruction tables, linked execution and native Rust.

The [A5 scalar profile](docs/decisions/0020-scalar-signatures.md) binds ordered input and result types to the complete extracted program. Its typed interpreter checks both conditional arms and evaluates one. Preserve the distinction between a type-correct operation and a proof that it cannot fault.

[Guarded returns](docs/decisions/0026-guarded-returns.md) give each invocation its own exit. Check every guard and fallthrough path, including any skipped calls. The A6 theorem preserves the selected result or first arithmetic fault through lowering to the typed stack.

[A12 result patterns](docs/decisions/0121-result-patterns.md) model a disjoint match on the [nested scanner’s](docs/decisions/0055-field-sequences.md) terminal result. Bind payloads by name before interpreting the arm expression. Check coverage and preserve every reason, depth and cursor through a separately decoded observation. Rust extraction and serialization remain outside this theorem.

A new function in an existing language fragment should need only a reviewed entry, contract and proofs. A new construct requires separate semantic rules and a preservation argument. Keep original bytes and source spans even if a later profile permits alternate spellings. The [I9 editor output](docs/decisions/0083-editor-diagnostics.md) maps the original A4–A6 byte offset to UTF-16 on the captured document. This display transformation stays outside extraction and replay. Require a checked mapping before sharing evidence across such spellings.

### Checking control flow across a crate

The [roadmap P0 flow check](docs/decisions/0066-control-flow.md) compares syntax and postfix graphs for A6. It checks the typed block paths and A7 tick transfers separately.

For a fixed build, extend the extracted call graph with basic blocks and their possible successors. Check entry points, branch targets, loop back edges, calls and continuations against the admitted semantics. Retain disconnected bodies in the inventory. Distinguish the closure of selected entries from a claim covering every body. For indirect and cross-crate calls, cover every possible target or justify a conservative interface contract. Check that every possible callee satisfies any such contract. Report unresolved calls under the profile’s existing admission rules.

Check that every permitted transition appears in the graph before using dominance to justify an ordering requirement. Acquisition before use is insufficient if an intervening call can release the resource. Track ownership through transfers, normal returns, panic and cleanup, with distinct rules for unwinding and abort. Check each permitted exit against the obligations still held there. Use loop invariants and checked recursive contracts for cyclic control flow. Keep functional results, termination and interference between threads as separate claims.

### Reusing evidence across changes

[J18](docs/decisions/0108-selective-impact-proof.md) checks which R0 roots a change reaches. [Per-generation depths](docs/decisions/0164-replay-depth.md) check acyclicity and the longest dependency path across edits. Q14 still compares selective and full replay. [H4](docs/decisions/0153-guard-maintenance.md) checks that the source mapping follows the exact guard binding even when the proof packet and proposal stay fixed. The [I13 compilation experiment](docs/decisions/0092-incremental-invalidation.md) applies invalidation to Python artifacts and leaves mandatory verification intact.

[Selective compilation](docs/decisions/0092-incremental-invalidation.md) contracts cycles in the static import graph of a repository revision before computing its reverse dependencies. One generation of Python compilation artifacts remains private to a differential experiment. Neither those artifacts nor the diagnostic report enter the replay consumer.

The [local store](docs/decisions/0009-local-evidence.md#invalidation) shares proof bytes. Each statement binds the complete request, so either R0 file can invalidate both graphs. Public replay always checks both roots. The [Q14 experiment](ROADMAP.md#selective-replay) separates the identity of a checked fact from its use in a request within one consumer run. Only the coordinator retains the previous generation. A [clean traversal](docs/q14-parallel-replay.md) can run concurrently in a separate process with its own inputs and outputs. The experiment cannot publish a decision or import a stored result. Persistent reuse requires a versioned profile with a checked connection to the new request.

1. Reconstruct the requested graph from current inputs. For each fact bind the typed proposition, source, definitions, semantics, target configuration, assumptions, proof rules, checker and typed premise identities. The consumer derives this dependency set. Keep proof identity separate so an alternative proof must itself be checked.
2. Compare the old and new graphs. Start with changed, added or removed facts and edges. Follow reverse dependencies in both graphs so a removed edge cannot hide an affected caller. Treat the index as a hint. If its completeness cannot be established, rebuild from the current inputs and run full replay.
3. Recheck affected facts in dependency order. Import an unchanged fact only through a proof or certificate permitted by the profile. Check its dependency closure against current policy, revocations and the new root. If the profile requires full kernel replay, retain that requirement. Follow the [admission rules](docs/admission.md#3-decision-procedure) for missing, invalid and conflicting evidence.
4. Derive a fresh decision for the whole request. On disagreement with a clean replay, withhold the affected result, preserve both traces and disable reuse for that scope pending investigation.

The [call graph comparison](docs/decisions/0035-call-graph-replay.md) checks each selected A4 export with its full transitive table. Both paths reconstruct the current crate. Reuse lasts for one generation in memory and requires agreement on the images, findings and reasons. The experiment measures index loss, a stale image and the cost of rebuilding after rejection.

## Compilation and composition

For a system claim, derive a theorem about the requested external behavior in a common proof assistant (Lean for the reference path). Use the existing plan and [bridge rules](docs/admission.md#3-decision-procedure) to connect each local result to that theorem. Checking the inventory of statements establishes which claims are present. Composition establishes what follows from them.

1. Bind each import to its exact contract. Check that the caller establishes the provider's preconditions and every permitted provider outcome satisfies the caller's requirements. For a drop-in replacement, prove that old valid calls remain valid and new guarantees imply the old ones on those calls. Preserve effects, ownership, failures and required progress. For recursive components use induction, an invariant or a checked assume-guarantee rule. A cycle of references cannot discharge itself.
2. For each external tool, replay proof terms or validate permitted certificates. Prove that the translated result entails the required proposition in the common logic. Bind both interpretations, the direction of implication and the observations preserved. An adapter's success report cannot discharge a bridge.
3. Discharge internal premises with the connected proofs. Keep discharged contracts in the audit trail and remove them from the assumptions of the external theorem. Expose every remaining approved premise and every missing link. Apply the existing disposition rules to the requested scope and preserve separately established local results.

The [A3 source example](docs/decisions/0016-component-composition.md) proves that two complementary differences meet the input bound for exact addition. It checks that a saturating provider suffices on those calls and derives the absolute difference for every external byte pair. The [incompatible import experiment](docs/decisions/0034-incompatible-components.md) keeps the local proofs valid, reroutes the final call to clamped subtraction and establishes the external failure on a reachable input. Restoring the original image recovers the full guarantee.

[Relay contracts](docs/decisions/0058-relay-contracts.md) generalize the wiring proof to arbitrary ordered F2 tables. Each successful call extends the frame and must justify its continuation. Each fault must satisfy the current postcondition without continuing. A six-entry example proves the external goal through two interchangeable providers and traces a changed middle import to a wrong result.

For example, a provider proved correct for wrapping addition can return 0 for `(254, 2)`. A caller proved correct assuming saturation expects 255. Both local proofs can pass. Their identical byte signatures cannot justify substitution. A proof restricted to sums below 256 would still leave the full byte contract open.

The [F1 pass](docs/decisions/0017-checked-lowering.md) carries the complete source behavior through a typed stack program. Replay binds the exact instruction rendering. The proof covers the structured program and leaves a separate obligation for each subsequent translation or interpreter.

The [F4 pass](docs/decisions/0036-register-machine.md) assigns F1 locals and stack positions to sixteen byte registers. It checks capacity before lowering to flat instructions with forward branches, arithmetic flags and explicit traps. The composed guarantee binds both renderings and preserves the original observations through the register machine.

The [F5 codec](docs/decisions/0045-binary-images.md) packs the register program into fixed-width words. Lean proves exact round trips, unique encoding and in-range execution. The worker checks the source guarantee through the actual binary frame alongside the F1 and F4 renderings.

[F6](docs/decisions/0071-native-leaves.md) relates three F5 arithmetic leaves to a modeled x86-64 byte subset with a private register convention. A literal image substitution can preserve every result and fault while corrupting a saved register. The checker binds the substituted bytes to a fresh counterexample. Encoding and execution in the model leave the object and loader boundary open.

[Independent F6 observations](docs/decisions/0100-independent-target-evidence.md) compare retained AL, DL and BL streams with the same F4 and F6 oracle. Consumer pins keep simulation and missing repeats visible. Agreement cannot establish hardware identity or qualify the target.

[F2](docs/decisions/0018-call-lowering.md) extends this relation to each entry in an acyclic module. Calls can reuse earlier functions and pass local results to later calls. The complete module and each public caller guarantee remain bound to the selected provider and contract revision.

[F3](docs/decisions/0021-scalar-lowering.md) extends preservation to the A5 interpreter. Typed stack instructions preserve every prior operand, construct fresh argument frames and link to earlier blocks. The caller inherits the callee’s proved result and first-fault behavior. The theorem binds the ordered module and its complete instruction rendering.

[Resource replay](docs/decisions/0027-f3-resources.md) counts executed F3 instructions and logical frame allocations. The metered semantics preserves the complete result or first fault on every typed stack. The bound follows linked callees, takes the larger cost of the two arms for each metric and covers every export of the exact target. Relating these counts to a native resource or deadline requires separate platform evidence.

[Peak storage](docs/decisions/0033-peak-storage.md) tracks live operand and frame slots at each F3 instruction boundary. It retains caller frames and pending operands throughout nested calls and releases callee storage on return. The checked table covers every export of the same linked image. These units do not describe native stack bytes.

The [D4 slot arena](docs/decisions/0053-slot-arena.md) assigns 16-byte slots in disjoint operand and frame regions under a fixed model. It carries D2's live-slot bounds to aligned intervals and checks both the exclusive end and the per-entry byte budget. Native layout and allocation remain separate obligations.

[Guarded resource replay](docs/decisions/0039-guarded-bounds.md) ties the A6 return order, its linked F3 image and all four bounds to the same compilation. Changing an unexecuted path preserves the actual charges and live-storage samples. Replay still checks the exact source and image, even for equal bounds.

[Source extraction](docs/decisions/0019-rust-extraction.md) resolves declarations and ordered call sites before constructing the table. Preserve the requested roots and all discovered items in the subject. The compiler theorem begins at the typed table. Changes to extraction or resolution require fresh comparisons with the Rust front end.

For a binary-level safety claim require a checked relation of the form

```text
project(behaviors_of_target(binary, platform))
    ⊆ allowed_behaviors_of_source(source, semantics)
```

Define the projection, initial states, observable events and treatment of undefined behavior. Exclude undefined behavior in the relevant source executions. Preserve the observations the property actually uses. Termination, timing, progress and information flow can require stronger relations. A translation validating one program and a proof of a compiler pass are both possible ways to establish a link. Compose only when the intermediate subjects and assumptions match exactly.

For an end-to-end claim cover the application, dependencies, runtime, compilation, linking, loaded image, execution platform and external contracts. Separate proof of a device model from evidence that deployed hardware conforms to it. Any residual assumption remains in the final statement. An open link restricts what can be claimed.

### Connecting native instructions to a loaded image

For each supported instruction set and calling convention, relate the last proved representation to target execution. Specify register and memory state, registers the callee may overwrite, alignment, traps and observable effects. Cover optimizations with a pass proof or validate the resulting artifact directly. Decoding bytes back to instructions checks encoding. Preserving behavior also requires a semantic argument.

Bind compiler output and handwritten assembly to the actual object bytes, symbols and relocation records. Check how symbol resolution, linker transformations and loader fixups produce the mapped instructions and data at the permitted addresses. Account for entry state, startup code, dynamic imports and runtime calls. Record the last checked boundary whenever a link remains open. An abstract machine image alone gives no native execution guarantee.

The [F7 checks for relocated F6 calls](docs/decisions/0095-relocated-leaf-use.md) keep a pointer vector separate from the checked fragment. The consumer reloads the exact inert bytes under independent pins and rechecks the available window before modeling a new use. The Lean guard assumes a correctly extracted leaf at the designated address.

## Interfaces and extensions

A backend advertises a versioned manifest of language features, theorem shapes, evidence kinds, dependencies, limits and required checker. An adapter emits a subject map, candidate evidence and diagnostics. Only a separately qualified checker may extend replay. Profile changes requiring a new checker receive the same review as changes to the trusted base.

The [S0 transport experiment](docs/decisions/0076-portable-bundle-evolution.md) keeps the candidate bundle separate from the consumer’s request, graph and decision. The build compares a migrated bundle with fresh replay under the independent plan. A transport revision never changes an evidence reference or waives a replay obligation.

The [experimental CLI and library](docs/decisions/0008-offline-interface.md) share the R0 evaluator. The table describes the wider target interface. Proof production still uses `make proofs`, and qualification currently reports outstanding release evidence.

| Interface | Inputs | Output |
| --- | --- | --- |
| `plan` | Subject, requested scope, local policy | Frozen inventory, required claims, unsupported features |
| `prove` | Plan, worker selection, resource limits | Candidate bundle and unresolved goals |
| `replay` | Independent subject, bundle, policy, trust snapshot | Decision, coverage and reasons without network access |
| `explain` | Decision and evidence graph | Requirement-to-proof path, trust and counterexamples |
| `diff` | Two plans or decisions | Changed statements, new assumptions, invalidated dependents |
| `qualify` | Profile, toolchain, environment matrix, test corpus | Reproducible release qualification report |

CI and library calls consume the same machine-readable results. Never parse a progress message as a decision. The default installation keeps sources local. Optional remote workers receive only authorized input slices and have no access to release credentials. Device profiles must preserve CPU-only replay for existing proofs.

The [Q01 comparison](docs/decisions/0043-reproduction.md) binds both R0 reports to the reviewed plan and proof packet. Independent host preparation remains a separate review.

The [S4.2 coverage diagnostic](docs/decisions/0028-release-coverage.md) checks each observation against a consumer-selected scope and a complete set of case and gate requirements. Its Lean model proves that every scope needs its own matching row. Origin, freshness, actual execution and independent release review remain separate requirements.

The [G1 release snapshot](docs/decisions/0104-release-gate-snapshot.md) compares both CPU simulation scopes for each environment and policy. It preserves disagreements between the unrelated R0 replay reports and leaves all [validation gates V1–V7](docs/qualification.md#4-reliability-and-performance) pending. S4.1 fixes the matrix and budgets. S4.2 reviews the evidence. S4.3 covers operational readiness and publication. S4.4 governs authorization and suspension for each configuration.

### Measuring verification work

[FIFO cancellation](docs/decisions/0064-fifo-cancellation.md) checks every attempt on one clock before projecting returned calls into C1. A cancellation after a turn preserves the original response, including failure. [Controlled settlement](docs/decisions/0105-observed-cancellation.md) samples the Rust implementation at two optimization levels against the exact event order and remaining queue. The scheduler and instrumentation are trusted for these finite observations.

[C5](docs/decisions/0079-queue-publication.md) projects matching release/acquire handoffs onto a versioned atomic slot. Publication bounds the oldest visible generation and reuse bounds the newest. With both edges, the canonical completed pairs replay against C1. Separate Rust observations check stamps as well as payloads.

[Controlled queue measurements](docs/decisions/0063-observed-queue.md) bind observed replies to the selected execution order as well as an independently checked FIFO history.

The [I3 reports](docs/decisions/0008-offline-interface.md#reviewing-a-guarantee) show [what the theorem requires](#reviewing-the-top-level-theorem) on the current R0 target. The [I4 comparison](docs/decisions/0022-checked-comparisons.md) checks both directions between explicit contract revisions per target, configuration and entry. Its result concerns the declared requirements. [I5](docs/decisions/0023-historical-implementations.md) checks both consumer-pinned source trees and any structured images against the current reviewed definitions. [I6](docs/decisions/0029-implementation-conformance.md) separately checks each eligible scalar range contract on its normalized implementation and transports the result or counterexample to any bound F3 image. Each root keeps its revision, configuration, target and actual domain. Trace each requirement to its root, discharged interfaces, open edges, exclusions and residual trust. Compare revisions against the same approved requirements. Show added, removed and changed premises with their affected roots and justifications. If the scope, bounds or semantics differ, show the change before comparing results. To establish that a replacement preserves the guarantee, check that the new conclusion implies the old one under the original assumptions across the original domain. Report an unproved comparison as open. Claim a strict improvement only if a witness or proof also rules out equivalence.

[I7](docs/decisions/0051-domain-partitions.md) divides a unary byte contract into adjacent I6 intervals. The kernel checks that each requested input occurs exactly once. It combines local proofs or lifts a checked violation for the same A5 entry and exact F3 image. This offline experiment leaves the historical comparison limits unchanged.

Keep this review separate from performance measurements. Proof bytes, lemma and property counts, solver agreement and test coverage describe workload or diagnostics. None measures the strength of a guarantee or confers release authority.

The [I1 harness](docs/decisions/0013-replay-measurements.md) records offline attempts against pinned tools and a workload fingerprint. Each sample must [match the input identities](docs/decisions/0042-measurement-scope.md) across the measured passes. It distinguishes full replay, reuse of stored bytes and selective reuse of checked facts. The [I2 workloads](docs/decisions/0014-dependency-scaling.md) use the same dependency selector with synthetic results. Compare the selected facts with the exact set that changed between full evaluations. The [H5 accounting experiment](docs/decisions/0077-h5-evaluation-records.md) links H1 export, rejection and offline replay observations by packet and checker. Keep timing, cache state, host identity and inference cost outside the semantic decision. Measure intake, planning, search, proof checking, source correspondence and publication separately. Report end-to-end cost including failed attempts, setup and cleanup. Record toolchain and cache state with each run.

The [joint replay budget](docs/decisions/0061-joint-budget.md) keeps measurements paired by run so that violations across several phases in one run count once. Missing work invalidates the comparison.

Use the same records for [performance and tool comparisons](ROADMAP.md#performance-and-tool-comparisons) and the [release budgets](docs/qualification.md#4-reliability-and-performance). Benchmark adapters must preserve each tool's actual claim, bounds and trusted dependencies. The [evidence policy](docs/admission.md#2-evidence-policy) determines which findings may enter replay. A benchmark result alone grants no authority.

### Continuous experimental validation

Use the [X1 experiment record](docs/research.md#experiment-record) to connect a design decision to a result someone else can challenge. Keep one versioned workload with its owning track. Reference its contract, implementation, proof inputs and adverse cases from replay, comparisons and qualification. Track I collects observations through the existing harness. Track X defines the comparison and assesses whether the observations answer the question. The consumer still reconstructs the claim independently.

1. **Define the question.** Before changing the checker, pin the workload and baseline. Freeze the contract, comparison scope, success criteria, repetitions and budgets. State the predicted difference and what would disprove it. Include a known good case, a deliberately wrong variant and a held-out change. Derive expected behavior from the reviewed requirement independently of the implementation under test.
2. **Locate the guarantee.** Follow the [top-level theorem](#reviewing-the-top-level-theorem) from the requested entry to the first and last representations covered by proof. List every trusted translation and open edge. If a proof starts at a normalized program, limit the result to that program until the source mapping is proved. Preserve a separate claim for any compiled artifact.
3. **Repeat after changes.** Run affected cases when a contract, implementation, checker, compiler or dependency changes. Compare selective and clean replay on the same inputs. Record semantic differences separately from resource costs. A changed contract needs a new baseline or a checked comparison over the original scope.
4. **Act on failures.** Preserve a minimized reproducer with its original inputs and expected result. Route unsupported constructs to the language profile, missing proofs to the obligation owner and measurement gaps to Track I. Retest a general fix on an unrelated example without special cases for fixture names or values. Follow the [incident procedure](docs/qualification.md#5-incident-and-upgrade-procedure) for suspected false admissions.

Independent reproduction (X6) uses a clean host, separately obtained inputs and a consumer-selected checker. After provisioning, replay exported proofs offline with producers and optional services absent. Treat an unavailable replay path as a gap and record any separate attempt to regenerate proofs. Compare statements, assumptions, outcomes and reasons exactly for the same scope. Evaluate performance against declared tolerances separately. Record disagreements and shared dependencies, including use of the same kernel on both hosts.

The [Track X research milestone](ROADMAP.md#research-milestone) concerns reproducibility of a stated result, including a negative result. It creates no admission status, deployment permission or prerequisite for unrelated profiles. Production use follows [release qualification](docs/qualification.md#1-maturity-and-release-evidence) for the exact supported configuration.

The [E6 retry model](docs/decisions/0052-log-retry.md) assigns one stable position to each single-writer request. After recovery, matching positions require matching payloads.

The [E7 replicated state machine](docs/decisions/0074-replicated-retries.md) applies each newly published command to a deterministic local value. A reboot reconstructs the value from the committed prefix. Equal progress implies agreement under one authentic writer history. A missing publication can prevent convergence.

The [E5 append log model](docs/decisions/0047-prefix-recovery.md) checks recovery under repeated crashes. An ordered durable write precedes each atomic publication. The [X5 recovery comparison](docs/decisions/0150-recovery-traces.md) checks both the remaining durable suffix and the visible prefix after every Rust interruption. Physical storage and the offline evidence store require their own checks.

### Comparing executions across targets

Extend the [paired scalar experiment](docs/decisions/0048-scalar-pairs.md) through the applicable representations, from the reference model and extracted program to intermediate code, instruction simulation and physical execution. Freeze the input corpus and observation relation first. For example, the scalar harness observes a panic for both overflow and underflow. Compare the fault direction only where both representations distinguish it. For nondeterministic behavior, check membership in the allowed observations for the recorded conditions.

The [G3 scalar trace check](docs/decisions/0072-comparable-execution-traces.md) records each actual argument frame and compares ordered calls across A5, A6, linked F3 blocks and four Rust builds. It reproduces a deliberately misreported panic in a separate single-call harness. A fault direction is observable only in the model.

For G4, use the existing [experiment record](docs/research.md#experiment-record) for each target. Pin the image, tool versions, optimization flags, processor features, execution environment and harness. Separate simulated and physical runs. Record missing runs, shared dependencies and the first comparable divergence. Preserve and minimize the failing case, then reproduce it independently. Withhold qualification for the affected configuration while a disagreement is unexplained. A finite match supplies diagnostics only. Collect device observations outside offline replay.

## Runtime assumptions

The [byte meter](docs/decisions/0038-meter-traces.md) demonstrates why delivery assumptions matter. Every complete frame advances the trace once, including a duplicate input. The [stream receiver](docs/decisions/0050-meter-stream.md) accepts arbitrary chunk boundaries, retaining a pending tag without emitting a reply. Ordered, serial byte delivery and an available reply channel remain assumptions.

Classify each environmental assumption as statically discharged, observable with a stated freshness bound, or explicitly trusted and unobservable. Record who enforces it, when and with what response. Where a condition can change between check and use, require an atomic guard, a stable lease or a proof covering the entire interval. A point-in-time observation cannot establish future behavior.

The [E3 meter monitor](docs/decisions/0062-meter-monitor.md) checks an abstract lease at each use. A deadline, generation, sequence, grant or readiness failure suppresses the frame and closes the gate. Restart requires a newer generation and a delivered reset. Lean checks the exact reply positions and E1 values. Authentic observations and atomic delivery remain environmental premises. For [stamped fragments](docs/decisions/0166-fragment-fence.md) retain at most the latest consecutive header. A restart or completion clears it before consulting the monitor. A finish without both matching labels forces withdrawal.

The [G1 premise check](docs/decisions/0073-platform-premise-withdrawal.md) requires current scratch availability at simulation time. A withdrawn slot can invalidate a new simulation without changing historical replay. The model assumes an atomic observation and use transition.

A missing monitor, stale observation or environment mismatch suspends deployment eligibility according to local policy. It leaves historical theorems scoped to their original assumptions. Runtime checks can enforce a precondition on each call. They cannot silently fill a missing universal proof.

See [qualification](docs/qualification.md) for the operating and release controls and [research choices](docs/research.md) for the scope of each candidate tool.
