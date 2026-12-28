# Architecture

**Proposed design** · [Admission rules](docs/admission.md) · [Delivery plan](ROADMAP.md)

A team receiving a component should be able to answer four questions offline. Which exact artifact was checked? What behavior was required? Which evidence establishes it? Which assumptions still have to hold? These answers are the product boundary.

## 1. Scope and independence

The first language is Rust. The reusable part is the protocol for specifications, subjects, claims, evidence, trust and replay. Each language, execution target and proof backend supplies its own versioned semantics and conformance suite. A shared protocol does not imply shared semantics.

- The reference distribution builds, tests, replays and upgrades in isolation. Its fixtures, trust configuration and release process live here. No sibling checkout, shared identity, privileged daemon, network service or accelerator is required.
- A local CLI and library share one evaluator. Optional Cargo, editor, CI, remote worker and registry adapters use versioned interfaces. Removing all adapters must leave offline replay intact.
- A consuming organization owns its policies. Domain rules enter as specifications and profiles. No authorization, orchestration, agent runtime or deployment logic belonging to a consumer belongs in the core.
- Start with one Rust workspace, one process for trusted evaluation and separate constrained worker processes. Split packages by trust and dependency direction when that boundary is useful. Avoid a mandatory distributed control plane.

### Layer coverage

The [ten verification layers](README.md#what-we-should-build) classify claims. They are not ten consecutive release gates. The same program may need several proofs at once. For example, an unsafe concurrent queue needs a memory model, an argument about its public API and a proof that concurrent operations preserve the queue's contract.

For each requested subject, entry point and configuration, reconstruct a coverage record for L1–L10. Record the following independently of producer suggestions.

| Field | Rule |
| --- | --- |
| Applicability | Identify the requested property or reachable feature that requires the layer. Justify exclusions with a checked scope boundary or a feature restriction. Unknown reachability leaves a gap. |
| Obligations | Identify every required proposition, dependency, bridge and the observation it preserves. Shared obligations have one identity and may support multiple layers. |
| Assumptions | Identify each premise, its owner, allowed use, validity interval and how the caller discharges or explicitly trusts it. |
| Result | Link checked evidence or record a specific reason the obligation remains open, unsupported, invalid or refuted. Report exclusions separately from successes. |

No producer may mark an obligation inapplicable. A recognized assumption may condition a theorem but cannot count as proof of a mandatory conclusion. The [layer roadmap](ROADMAP.md#layer-roadmap) associates each layer with a concrete failure test.

For the first source profile, L1 supplies byte semantics and the source mapping. L4 supplies the saturation contract. The grammar excludes references, unsafe code, concurrency and persistent effects. The checker must establish those exclusions for this input. The result assumes adequate execution resources and makes no L6 bound or L8–L10 execution claim. Adding a foreign call puts the function outside this profile even if sample outputs stay the same.

## 2. What acceptance means

For a subject `s`, semantics `M`, assumptions `A` and property `P`, the basic safety claim is

```text
for every modeled environment e, input x and trace t,
  A(x, e) and t in Behaviors(M, s, x, e)
  imply P(x, t).
```

This is a statement over every modeled behavior. It can hold vacuously when the assumptions are contradictory or the model has no behaviors. Require a satisfiable domain and coverage of all admitted inputs. Total correctness additionally requires defined execution and a termination argument for each input. Reactive systems instead specify progress events, fairness and an explicit model of scheduling or failures. Relational properties such as noninterference quantify over related executions and require a separate theorem shape.

A **profile** fixes the supported constructs, semantics, mandatory claims, permitted proof methods, target coverage, trust budget and qualification cases. A **policy** selects an approved profile revision and may tighten it. Dropping a required property creates a different profile. The submitting worker cannot choose either minimum.

A **claim** is a typed proposition about one subject. The consumer reconstructs its statement from approved inputs. The individual theorem, its dependencies, and the justification connecting it to the requested subject must all check. A theorem about a model is useful even when that connection remains open. Report it at model scope.

## 3. Data flow and trust boundaries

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

### AI-assisted development

**AI proposes implementations and proofs. A deterministic verification system decides whether those proofs are valid.**

The [development loop](README.md#where-ai-changes-everything) is an optional way to produce inputs to the checker. The diagram above shows the independent decision path. Protect the reviewed specification, policy, approved dependencies and checker from changes by the producer. Give a worker a frozen request, an isolated working copy and a budget. It returns a candidate patch, proposed proofs and diagnostics. A worker's confidence, token count or successful prior run has no bearing on validity.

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

### Trusted computing base

For each claim list everything whose incorrect behavior could make a false claim pass. Include parsers, obligation generation, model definitions, bridge validators, proof kernels, configuration and policy evaluation, and the platform that executes them. Record translation, libraries, solver, compiler, linker, runtime, OS and hardware assumptions where relevant. Classify each dependency as proved, independently checked, explicitly trusted, or outside the claim with a justification. An unchecked dependency that affects the claim cannot be placed outside it.

The initial model profile trusts the reviewed domain and model, a pinned Lean kernel with a declared foundational axiom set, statement reconstruction and the replay host. Source claims add a source semantics and correspondence check. An ordinary compiler introduces a further trust dependency for executable use. A reproducible build establishes artifact identity, never semantic equivalence by itself.

Minimize this base by separating search from checking, replaying declarations in a clean environment and replacing trusted translations with checked refinements. Multiple tools agreeing is useful diagnostic evidence. Shared front ends and common semantic mistakes can make them agree incorrectly.

## 4. Specifications and change control

Maintain stable requirement IDs linked to a controlled specification revision, positive and negative examples, owner, review record, formal clauses and produced obligations. Specify preconditions, return values, permitted mutations, exceptional exits and progress. For systems include allowed traces, external calls, persistence ordering, failure injection points and recovery.

Before proof search, check satisfiability where decidable, require witnesses for mandatory cases, and test a deliberately wrong implementation. A witness establishes nonemptiness only. Review missing behaviors separately. For example, a contract constraining only successful responses can admit a service that always returns an error.

Treat contract edits separately from proof repairs. Flag narrowed preconditions, enlarged allowed outcomes, added axioms, erased obligations, smaller bounds, new trusted dependencies and changed build coverage. Require explicit review of these changes. Where feasible prove that prior client assumptions still suffice and that new guarantees imply the old ones. Otherwise issue a new contract revision and invalidate affected decisions. AI can propose specifications, examples, invariants or proof terms. It has no right to approve a weakened target.

## 5. Rust semantics and expansion

The first [closed profile](docs/first-profile.md) uses a tiny language with precise arithmetic and no ambient effects. Expand one semantic feature at a time. Every extension needs a syntax and behavior definition, a mapping from actual inputs, proof rules, negative examples, diagnostic spans, independent replay and performance measurements.

| Area | What a profile must settle before admitting it |
| --- | --- |
| Language and configuration | Edition, target layout, feature resolution, conditional code, macro expansion, generated files, monomorphization and panic strategy. |
| Safe memory management | Moves, borrows, lifetimes, drops, initialization, valid values and allocation identity. Model the trusted library boundary. |
| Unsafe Rust | Pointer provenance, aliasing, alignment, layout and deallocation. Prove safe API invariants over every allowed client, including failure paths. |
| Functional behavior | Bit widths, overflow, casts, division, indexing, panics, unwinding, termination and effects. Floating point needs separate rounding, exceptional value and target rules. |
| Concurrency and async | Memory model, synchronization, permitted reorderings, interference, cancellation, linearization points, fairness and liveness. Race freedom alone leaves deadlocks possible. |
| Resources and time | Cost units, allocator, stack, work bounds, contention, preemption and platform contract. A measured latency percentile cannot establish a worst-case deadline. |
| Persistence and distribution | Durable writes, torn records, crash points, restart, duplication, reordering, partitions and clock assumptions. Prove safety and progress separately. |
| FFI and external calls | ABI, ownership transfer, callbacks, unwinding, return and side-effect contracts. Check each implementation or expose the explicit external assumption. |
| Compiler and target | Source, intermediate forms, object code, linked image, loader, ISA, devices, memory ordering and permitted external events. |

Use a typed representation for claims and interfaces. Preserve backend-specific terms and semantics alongside it. Rust MIR is a possible extraction point. A parser or MIR exporter gets no automatic authority to define what the original Rust meant. Resolve unsupported macros, build scripts, native libraries, dynamic dispatch or dependencies conservatively. A changed feature combination is a distinct subject unless a checked family theorem covers it.

## 6. Composition across components and layers

Compose a component only when its caller establishes its preconditions, its guarantees imply the caller's needs and the two agree about effects, resource ownership and failure modes. Bind every imported fact to its exact contract. Use an explicit induction, invariant or assume-guarantee proof for recursive components. Cyclic references alone cannot discharge one another.

For a binary-level safety claim require a checked relation of the form

```text
project(behaviors_of_target(binary, platform))
    ⊆ allowed_behaviors_of_source(source, semantics)
```

Define the projection, initial states, observable events and treatment of undefined behavior. Exclude undefined behavior in the relevant source executions. Preserve the observations the property actually uses. Termination, timing, progress and information flow can require stronger relations. A translation validating one program and a proof of a compiler pass are both possible ways to establish a link. Compose only when the intermediate subjects and assumptions match exactly.

For an end-to-end claim cover the application, dependencies, runtime, compilation, linking, loaded image, execution platform and external contracts. Separate proof of a device model from evidence that deployed hardware conforms to it. Any residual assumption remains in the final statement. An open link restricts what can be claimed.

## 7. Extensibility and operating modes

A backend advertises a versioned manifest of language features, theorem shapes, evidence kinds, dependencies, limits and required checker. An adapter emits a subject map, candidate evidence and diagnostics. Only a separately qualified checker may extend replay. Profile changes requiring a new checker receive the same review as changes to the trusted base.

Recommended commands below describe intended interfaces. No command is implemented by this design.

| Interface | Inputs | Output |
| --- | --- | --- |
| `plan` | Subject, requested scope, local policy | Frozen inventory, required claims, unsupported features |
| `prove` | Plan, worker selection, resource limits | Candidate bundle and unresolved goals |
| `replay` | Independent subject, bundle, policy, trust snapshot | Decision, coverage and reasons without network access |
| `explain` | Decision and evidence graph | Requirement-to-proof path, trust and counterexamples |
| `diff` | Two plans or decisions | Changed statements, new assumptions, invalidated dependents |
| `qualify` | Profile, toolchain, environment matrix, test corpus | Reproducible release qualification report |

CI and library calls consume the same machine-readable results. Never parse a progress message as a decision. The default installation keeps sources local. Optional remote workers receive only authorized input slices and have no access to release credentials. Keep CPU-only checks first-class even as device profiles are added.

## 8. Runtime boundary

Classify each environmental assumption as statically discharged, observable with a stated freshness bound, or explicitly trusted and unobservable. Record who enforces it, when and with what response. Where a condition can change between check and use, require an atomic guard, a stable lease or a proof covering the entire interval. A point-in-time observation cannot establish future behavior.

A missing monitor, stale observation or environment mismatch suspends deployment eligibility according to local policy. It leaves historical theorems scoped to their original assumptions. Runtime checks can enforce a precondition on each call. They cannot silently fill a missing universal proof.

See [qualification](docs/qualification.md) for the operating and release controls and [research choices](docs/research.md) for the scope of each candidate tool.
