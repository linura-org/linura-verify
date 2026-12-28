# Linura Verify

A proposed standalone system for checking claims about Rust software. A consumer chooses a policy, supplies the exact subject and receives a decision with replayable evidence, explicit assumptions and a precise scope.

**Status** · Architecture and roadmap for review. There is no released verifier, verified Rust compiler or production assurance claim. The [worked example](docs/first-profile.md) includes a small executable design check.

## What we should build

Build a standalone system that lets a consumer check what a Rust program is guaranteed to do, from its formal specification down to execution on a particular machine. Start with an offline verifier for a small Rust subset. Extend the scope only when the evidence connects each new layer to the previous claims.

| Layer | Verification objective |
| --- | --- |
| L1 · Language semantics | Define the supported Rust language and its execution semantics mathematically. |
| L2 · Memory safety | Prove ownership, borrowing, lifetimes, allocation and pointer validity. |
| L3 · Unsafe Rust | Prove that unsafe implementations preserve their public safety guarantees. |
| L4 · Functional correctness | Prove that implementations satisfy their intended specifications. |
| L5 · Concurrency | Prove synchronization, atomicity, race freedom and specified progress properties. |
| L6 · Resource correctness | Prove memory limits, stack bounds, allocation budgets and execution bounds where feasible. |
| L7 · Temporal correctness | Prove state transitions, recovery, rollback and crash consistency. |
| L8 · Compiler correctness | Prove that optimizations and transformations preserve permitted behavior. |
| L9 · Binary correctness | Verify that executable machine code corresponds to the verified implementation. |
| L10 · Environmental correctness | Model hardware, operating systems, drivers and external dependencies. Make assumptions explicit. |

The [layer roadmap](ROADMAP.md#layer-roadmap) gives each layer a first deliverable and a test that should prevent a false claim. The [architecture](ARCHITECTURE.md#layer-coverage) explains how to decide which layers a particular program needs.

## Where AI changes everything

**AI proposes implementations and proofs. A deterministic verification system decides whether those proofs are valid.**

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

The chart shows the intended end-to-end path. Human reviewers approve the specification. AI can help refine it, discover loop invariants and lemmas, construct and repair proofs, analyze counterexamples, refactor code and update proofs after changes. A person or a conventional tool can perform every proposal step. Replay works offline with the producer removed.

The retry arrow applies to a failed proof attempt under a fixed goal and a finite budget. A changed implementation gets a new plan. A changed requirement goes back to review. A validated counterexample refutes the claim for that implementation. Exhausting the budget leaves an open goal inconclusive.

“Accepted” here means the checker has established **all required source claims**, including correspondence to the exact Rust implementation. The first release stops there. The executable needs its own checked compilation and linking evidence. Deployment also depends on the environmental contract.

## Roadmap at a glance

| Milestone | Evidence delivered |
| --- | --- |
| S0–S1 · Model | A precise contract and a replayable Lean proof for a small arithmetic model. |
| S2 · Rust source | A checked connection between that model and the exact Rust function. |
| S3–S4 · Offline release | Independent replay, repeatable decisions and qualification for a published subset. |
| Expansion tracks A–J | Additional language features, systems properties, target proofs and optional [AI-assisted workflows](ROADMAP.md#ai-assisted-development). |
| E1–E4 · End-to-end demonstration | One theorem linking observable device behavior to a specification on a named platform. |

## Feasibility

| Objective | Feasibility |
| --- | --- |
| Automatically verify every possible property of every arbitrary Rust program | Mathematically impossible |
| Design a Rust subset in which every accepted program carries proofs of required properties | Possible |
| Build an end-to-end verified production system under explicit assumptions | Possible in principle, extremely challenging at scale |

The halting problem prevents a universal, always-terminating, sound and complete automatic verifier for arbitrary programs. Increasing the token budget cannot eliminate that limitation.

However, we can require that programs carry sufficient evidence before they are accepted.

This rule permits an inconclusive result even for correct code. Acceptance means that the specified properties hold for the identified subject under the named semantics and assumptions. The reader must be able to see whether that subject is a mathematical model, a Rust implementation, an executable or a deployed system.

## Design documents

| Start here | Question answered |
| --- | --- |
| [Architecture](ARCHITECTURE.md) | Where do the proofs come from, and what must be trusted? |
| [Admission and replay](docs/admission.md) | Exactly when can a consumer accept an artifact? |
| [First proof profile](docs/first-profile.md) | What would a complete small proof look like? |
| [Qualification and operations](docs/qualification.md) | How does a profile earn and retain production status? |
| [Roadmap](ROADMAP.md) | What ships first, what can proceed independently and what is research? |
| [Research and tool choices](docs/research.md) | Which techniques can we reuse, and where do their guarantees end? |

The first interface will be an offline command-line tool. No Linura or Evolunor installation, account, policy, data format, repository, service or AI model is required. Other consumers use the same public contracts.

## Try the design example

Run `python3 examples/check_design.py` with Python 3.10 or newer. It exercises both arithmetic contracts, checks for reversed arguments and tests whether incomplete proofs could be combined across targets. It reads no project code, invokes no prover and issues no verification results.

[Apache License 2.0](LICENSE)
