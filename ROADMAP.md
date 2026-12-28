# Delivery roadmap

**Status** · Design for review. No stage below has shipped. Progress is measured by independently reproducible results. A profile advances only within the scope it has qualified.

**First useful outcome** · A consumer can bring an exact Rust function, a locally approved contract and a portable proof bundle to an offline machine. One command checks the requested properties or explains precisely why it cannot. The consumer needs no access to the system that generated the proof.

## 1. Delivery sequence

```mermaid
flowchart TD
    A["S0 · Contract"] --> B["S1 · Model proof"]
    B --> C["S2 · Rust correspondence"]
    C --> D["S3 · Offline product"]
    D --> E["S4 · First qualified release"]
    C --> F["Language and systems profiles"]
    C --> G["Compiler and target proofs"]
    B --> H["Optional proof automation"]
    F --> J["Scoped end-to-end case study"]
    G --> J
    E --> J
```

Development of individual experiments can start early. Qualification follows the dependencies in the tables. Neither AI nor a verified general Rust compiler is on the critical path for the first source release.

### S0 · Freeze the scope before implementing a verifier

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S0.1 | Versioned M0 and R0 grammar, semantics, theorem shapes, exclusions and trust register. | Independent reviewer can derive D, T, S, F, E and B from the [first profile](docs/first-profile.md) and identify the trusted assumptions. |
| S0.2 | Request, bundle, graph and decision schemas. Canonical encoding, content identities, limits and status codes. | Independent encoders agree on valid bytes. Ambiguous inputs and unknown critical revisions fail fixtures. |
| S0.3 | Standalone Rust workspace, offline fixtures, toolchain pins, threat model and CI entry point. | A clean checkout with declared dependencies runs the corpus without network, AI, credentials or sibling repositories. |

**Decision to record** · Select proof export and kernel replay formats after a minimal interoperability experiment. Include rejected options, supported versions, licensing and the exact remaining trust base.

### S1 · A real proof about a model

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S1.1 | Formal M0 syntax, evaluation, errors and natural-number specification in Lean 4. | The evaluator is total on well-typed trees. Reject unsupported operations, empty domains and ambiguous bindings. |
| S1.2 | Machine-checked proof for the saturation example and a second independent function with a different contract. | Replay D, T, S, F and E or their applicable counterparts from a clean environment. Exhibit a checked counterexample for a faulty implementation. |
| S1.3 | Trusted statement reconstruction, axiom audit and offline replay with producer disabled. | Wrong theorem, proof placeholder, unapproved transitive axiom and source-scope request cannot pass. Q01–Q04, Q09 and Q11 apply. |

**Milestone** · Publish an experimental model bundle and its complete trust report. If a tool requires executing producer scripts in the checker, keep the result experimental and replace that path before qualification.

### S2 · Connect the proof to exact Rust source

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S2.1 | Closed R0 parser, type and feature checks, pinned Rust build inventory, source map and independent differential corpus. | Every admitted construct has a documented interpretation. Extra items, macros, wrong widths and conditional configuration are caught. |
| S2.2 | Checked source-to-model correspondence for the R0 grammar, preserving all required observations. | A wrong variable binding, reordered branch or altered arithmetic fails B. A fresh proof against an unrelated model fails. |
| S2.3 | End-to-end source replay on an unrelated consumer example, such as a byte difference clamped at zero. | The consumer can change the contract, see the new obligations and reproduce a scoped decision without modifying the evaluator. Q05, Q06, Q10 and Q15 apply. |

**Milestone** · Publish R0 as experimental only after B checks. If correspondence remains open, keep shipping M0 evidence and report the source gap explicitly. Do not relabel the model result.

### S3 · Package independent replay

| Work item | Deliverable | Exit test |
| --- | --- | --- |
| S3.1 | Shared library and CLI for planning, proof import, replay, explanations, comparison and qualification. | Human and machine reports agree. No unknown status, malformed output or interrupted process grants admission. |
| S3.2 | Isolated producers, bounded decoding, atomic evidence store, dependency invalidation and cold replay. | Q07, Q08, Q13 and Q14 pass. Replay works after deleting the producer and caches. |
| S3.3 | Version negotiation, migrations, local trust policy, revocation and recovery tooling. | Q12 and Q16 pass. An older backup or manifest cannot restore withdrawn trust. |

**Milestone** · Publish candidate bundles with independent reproduction instructions. Shadow the decisions alongside existing build checks. Record disagreements and adoption costs.

### S4 · Qualify one narrow production release

1. Freeze the exact R0 support matrix and performance budgets. Publish the language exclusions, remaining trust assumptions and observed failure modes.
2. Run all applicable [Q01–Q16 cases and release gates](docs/qualification.md) on the release artifacts. Measure minimum, typical and stressed environments. Require clean replay by an independent reviewer.
3. Exercise installation, offline use, update, migration, rollback, incident response and disaster recovery. Publish the versioned evidence, operating guide, limitations and support commitments.
4. Authorize only the qualified profile and target combinations. Keep other profiles experimental. A regression can suspend a single combination without expanding trust elsewhere.

**Release boundary** · The first qualified product checks specified source-level properties for a closed fragment. It makes no claim about arbitrary Cargo packages or the semantics of their compiled binaries.

## 2. Expansion tracks

Each track uses the same sequence of semantics, claims, positive and negative corpus, replay, integration, performance baseline and independent qualification. Promote individual capabilities. No consumer must adopt every backend.

| Track | Starts from | First defensible result | Guard against overclaiming |
| --- | --- | --- | --- |
| A · Safe Rust | S2 | Add structured control flow, loops with invariants and variants, then slices, borrowing, enums, generics and multi-module crates in separate profiles. Compare extraction with Aeneas. | Require exact feature inventory, semantics and correspondence for each extension. |
| B · Unsafe and FFI | A's ownership model | Prove a fixed-capacity buffer's safe interface, initialization and drop invariants. Then validate one explicit foreign ABI contract. | Expose allocator, provenance, aliasing, unwinding and foreign assumptions. |
| C · Concurrency | A's state semantics | Verify a bounded queue's invariants and linearizability. Introduce weak memory, cancellation and progress separately. | Record scheduler bounds and fairness. Bounded schedules cannot establish unbounded progress. |
| D · Resources | S2 | Prove allocation count and stack bound for a fixed-work routine. Extend to cost models and deadlines for a specified platform. | Validate units and target assumptions separately from measurements. |
| E · Persistence and protocols | A's state semantics | Prove recovery of a small append-only log across modeled crashes. Then add retries and a replicated state machine. | State storage ordering, network and fault assumptions. Check repeated recovery. |
| F · Compiler and binary | S2 | Validate one lowering pass for R0, then one complete path through linking to a fixed ISA and loaded image. Compare verified compilation with per-artifact validation. | Require matching intermediate semantics and a checked observation relation at each step. |
| G · Devices and environment | F's target model for binary claims | Verify one GPU kernel's index safety, synchronization and launch preconditions. Add separate functional and numerical claims. | Identify trusted driver, compiler and device behavior. Keep CPU replay independent. |
| H · Proof automation | S1 | Compare human, automated and optional AI-generated proofs under identical goals, budgets and checker rules. | Measure checked goals, proof size, maintenance cost and replay cost. Reject weaker specifications and extra assumptions. |
| I · Integration and scale | S3 | Cargo and CI adapters, editor diagnostics, optional isolated remote workers, policy distribution and registry mirrors. | Test disconnection, tenant isolation, stale results and local replay without services. |
| J · Verifier assurance | S1 | Formalize decision invariants, verify critical graph and policy checks, evaluate independent kernel replay and minimize trusted parsers. | Publish the remaining trust boundary and any common dependencies between checkers. |

## 3. End-to-end research milestone

Select one deliberately small deployed system. A byte meter on a fixed embedded target is a useful first candidate. Define its observable input, return, reset and error events before choosing the compiler path.

- **E1** · Specify a complete device behavior, including invalid inputs, initialization, repeated events and progress. Map every requirement to a statement and every external dependency to an assumption.
- **E2** · Connect qualified components, state transitions and target compilation through the final image. Check loader, entry state, memory map, runtime calls, interrupt model and I/O mapping. Add only the expansion tracks actually exercised.
- **E3** · Validate the environmental contract and distinguish proved, monitored and trusted premises. Independently reproduce the full proof graph. Inject a failure at each boundary and confirm the claim is withheld or narrowed.
- **E4** · Publish one end-to-end theorem for the exact platform and assumptions, together with replayable evidence and known limits. Repeat on a second unrelated use case before generalizing any interface.

This milestone remains open while a required link is unproved or the assumptions do not justify the claim. Individual source profiles can continue to ship independently.

## 4. First implementation backlog

| Order | Change | Acceptance artifact |
| --- | --- | --- |
| 1 | Specify M0 and R0 syntax, semantics and the first mandatory statements. | Reviewed grammar, conformance inputs and expected outcomes. |
| 2 | Define minimal request and decision schemas with canonical test vectors. | Valid, malformed, unsupported, incomplete and conflicting examples. |
| 3 | Establish a clean Rust and Lean build with isolated offline checks. | Reproduction log and exact dependency inventory. |
| 4 | Implement the M0 evaluator and prove the saturation contract. | Replayable declarations and transitive axiom inventory. |
| 5 | Reconstruct the expected proposition and replay it independently. | Valid proof accepted at model scope, altered goal refused. |
| 6 | Add R0 parsing, build identity and checked correspondence. | First source decision and a counterexample for each broken bridge. |

Keep a visible register of unresolved obligations, tool limitations, trust dependencies, qualification failures and changes in coverage. Report progress by checked requirements and independently replayed subjects. Lines of code, passing workflows and generated proof counts are secondary diagnostics.
