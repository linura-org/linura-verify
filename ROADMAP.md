# Roadmap

The first release will let a developer check a proof against a Rust function on an offline machine. It will support a small subset of Rust with two worked examples, [saturating addition and clamped subtraction](docs/first-profile.md). The checker will report the properties it established, the assumptions it used and any missing evidence.

The project is in design review. The [repository checks](CONTRIBUTING.md#local-checks) cover design consistency and compare Python, Rust and Lean on the two arithmetic examples. The [engineering milestones](docs/engineering.md#build-milestones) describe the path from a working build to release qualification.

## First release

```mermaid
flowchart TD
    A["S0 · Contract"] --> B["S1 · Model proof"]
    B --> C["S2 · Rust correspondence"]
    C --> D["S3 · Offline replay"]
    D --> E["S4 · First qualified release"]
    C --> F["Language and systems profiles"]
    C --> G["Compiler and target proofs"]
    B --> H["Optional proof automation"]
    F --> J["Embedded system case study"]
    G --> J
    E --> J
```

The first implementation tasks are S0.1 through S2.3 in the order below. Work on proof automation can start once a model proof can be replayed. Compiler and hardware proofs can proceed independently of the first release.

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
| S3.3 | Version negotiation, migrations, local trust policy, revocation and recovery tooling. | Q12, Q16 and Q20 pass. An older backup or manifest cannot restore withdrawn trust. |

Publish candidate bundles with instructions for independent replay. Run the checker alongside existing builds without blocking them. Record disagreements and the cost of running each check.

### S4 · Release qualification

1. Freeze the exact R0 support matrix and performance budgets. Publish the language exclusions, remaining trust assumptions and observed failure modes.
2. Run all applicable [Q01–Q21 cases and release gates](docs/qualification.md) on the release artifacts. Measure minimum, typical and stressed environments. Require clean replay by an independent reviewer.
3. Exercise installation, offline use, update, migration, rollback, incident response and disaster recovery. Publish the versioned evidence, operating guide, limitations and support commitments.
4. Authorize only the qualified profile and target combinations. Keep other profiles experimental. A regression can suspend a single combination without expanding trust elsewhere.

Qualification covers only the published subset and configurations. Arbitrary Cargo packages and compiled binaries remain outside the first release.

## Expansion tracks

Each extension needs its own semantics, claims, passing and failing examples, replay tests and performance baseline. Qualify extensions independently so a project can adopt one without installing every backend.

| Track | Starts from | First deliverable | Limits to document |
| --- | --- | --- | --- |
| A · Safe Rust | S2 | Add structured control flow, loops with invariants and variants, then slices, borrowing, enums, generics and multi-module crates in separate profiles. Compare extraction with Aeneas. | Require exact feature inventory, semantics and correspondence for each extension. |
| B · Unsafe and FFI | A's ownership model | Prove a fixed-capacity buffer's safe interface, initialization and drop invariants. Then validate one explicit foreign ABI contract. | Expose allocator, provenance, aliasing, unwinding and foreign assumptions. |
| C · Concurrency | A's state semantics | Verify a bounded queue's invariants and linearizability. Introduce weak memory, cancellation and progress separately. | Record scheduler bounds and fairness. Bounded schedules cannot establish unbounded progress. |
| D · Resources | S2 | Prove work and allocation bounds for a fixed-work routine. Extend to stack and deadline claims with target evidence from F. | Validate units and target assumptions separately from measurements. |
| E · Persistence and protocols | A's state semantics | Prove recovery of a small append-only log across modeled crashes. Then add retries and a replicated state machine. | State storage ordering, network and fault assumptions. Check repeated recovery. |
| F · Compiler and binary | S2 | Validate one lowering pass for R0, then one complete path through linking to a fixed ISA and loaded image. Compare verified compilation with per-artifact validation. | Require matching intermediate semantics and a checked observation relation at each step. |
| G · Devices and environment | F's target model for binary claims | Verify one GPU kernel's index safety, synchronization and launch preconditions. Add separate functional and numerical claims. | Identify trusted driver, compiler and device behavior. Keep CPU replay independent. |
| H · Proof automation | S1 | Compare human, automated and optional AI-generated proofs under identical goals, budgets and checker rules. | Measure checked goals, proof size, maintenance cost and replay cost. Reject weaker specifications and extra assumptions. |
| I · Integration and scale | S3 | Cargo and CI adapters, editor diagnostics, optional isolated remote workers, policy distribution and registry mirrors. | Test disconnection, tenant isolation, stale results and local replay without services. |
| J · Verifier assurance | S1 | Formalize decision invariants, verify critical graph and policy checks, evaluate independent kernel replay and minimize trusted parsers. | Publish the remaining trust boundary and any common dependencies between checkers. |

### AI-assisted development

Implement the [proposal and repair loop](ARCHITECTURE.md#ai-assisted-development) incrementally. Every phase uses an existing consumer-selected checker. No inference service is required to build or replay the reference examples.

| Phase | Depends on | Deliverable | Completion test |
| --- | --- | --- | --- |
| H1 · Frozen goals | S1 | A common worker interface, fixed goals, bounded attempts and structured diagnostics. Start with a scripted producer. | Disable all producers and replay the exported proofs offline. A candidate changing the goal or adding an axiom fails. |
| H2 · Proof search | H1 | Optional model adapters for lemma discovery, proof construction and repair. Add loop invariant discovery when A supports loops. | Recheck every new lemma and invariant. A timeout cannot close a goal. Bound the cost of the entire retry chain. |
| H3 · Code repair | H2 and S2 | Use validated counterexamples to propose implementations and refactorings. Expose contract suggestions as separate reviewable changes. | Repair the overflowing guard. The old witness remains attached to its original subject. Reject a proposed precondition that removes the failing input. |
| H4 · Incremental maintenance | H3 and S3 | Rebuild the affected proof graph on code or dependency changes. Compare reused proofs against full clean replay. | A changed binding invalidates its mapping. A shared premise change reaches every dependent. Cold and incremental decisions agree. |
| H5 · Evaluation | H4 | Compare unaided, conventional automated and AI-assisted search on frozen tasks and held-out changes. | Report checked goals over all attempted goals, failures by reason, effort, inference cost, proof size, replay time and repair cost. Retain runs that time out. |

Use identical specifications, checker versions and declared resource ceilings. Record human effort separately. Repeat stochastic searches and report variability. Require the same decision for the same completed replay across producers. Publish no cost or productivity claim without a measured baseline.

## Layer roadmap

The first release covers [language semantics and functional correctness](ARCHITECTURE.md#verification-layers) for the arithmetic subset. An executable also needs evidence for compilation and linking. Deployment adds the platform assumptions and any other properties the application relies on.

| Layer | Work and prerequisites | First evidence to deliver | Case that must fail |
| --- | --- | --- | --- |
| L1 · Language semantics | S0.1 → S1.1 → S2.1–S2.2, then A | Formal byte semantics and a checked map of source bindings, evaluation order and errors to the model. | Swap the parameters in the map for a noncommutative function. |
| L2 · Memory safety | A after S2 | A slice operation with proved bounds, valid borrows and lifetimes through return and drop. | Read beyond the end of an empty slice. |
| L3 · Unsafe Rust | B after A establishes ownership semantics | A safe buffer API preserving initialization and allocation invariants on normal and exceptional exits. | Publish an element before initialization. |
| L4 · Functional correctness | S0.1 → S1.2–S1.3 → S2.3 | Total correctness of saturation and clamped subtraction for all byte inputs, with separate source mappings. | Return a safe constant or silently shrink the input domain. |
| L5 · Concurrency | C after A defines shared state | A queue history that refines the sequential contract under a named memory model. Prove progress separately under stated fairness. | Accept two successful removals of the same unique item. |
| L6 · Resource correctness | D after S2, F for machine bounds | Derive work and allocation bounds in defined units. Connect stack or time claims to a specific target and calling convention. | Add an allocation on an error path or exceed the declared stack bound. |
| L7 · Temporal correctness | E after A defines state transitions | A log recovers a permitted committed prefix after rollback, interrupted writes and repeated recovery. | Crash a second time during rollback and expose an uncommitted entry. |
| L8 · Compiler correctness | F after S2.2 | Validate one lowering pass for a fixed arithmetic and error model, then compose passes with matching interfaces. | Move a potentially overflowing addition ahead of its guard. |
| L9 · Binary correctness | F after L8 establishes the required pass chain | Link source observations to an identified loaded image, including relocation, entry state and runtime dependencies. | Replace a linked object after verifying intermediate code. |
| L10 · Environmental correctness | G and E1–E4 for the selected platform | Identify the device, OS or bare-metal runtime, driver and external contracts. Document monitored and unobservable assumptions and test withdrawal of eligibility. | Change a launch constraint or expire an observation between admission and use. |

## Embedded system case study

The proposed case study takes the byte meter from the first release onto a single embedded target. Its specification must describe the events visible at the device boundary, including resets, errors and repeated inputs.

- **E1** · Specify a complete device behavior, including invalid inputs, initialization, repeated events and progress. Map every requirement to a statement and every external dependency to an assumption.
- **E2** · Connect qualified components, state transitions and target compilation through the final image. Check loader, entry state, memory map, runtime calls, interrupt model and I/O mapping. Add only the expansion tracks actually exercised.
- **E3** · Validate the environmental contract and distinguish proved, monitored and trusted premises. Independently reproduce the full proof graph. Inject a failure at each boundary and confirm the claim is withheld or narrowed.
- **E4** · Publish one end-to-end theorem for the exact platform and assumptions, together with replayable evidence and known limits. Repeat on a second unrelated use case before generalizing any interface.

This milestone remains open while a required link is unproved or the assumptions do not justify the claim. Individual source profiles can continue to ship independently.

Track which requirements have independently replayable proofs. List open obligations, trusted dependencies, tool limitations and qualification failures alongside the results.
