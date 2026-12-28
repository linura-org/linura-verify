# Linura Verify

A proposed standalone system for checking claims about Rust software. A consumer chooses a policy, supplies the exact subject and receives a decision with replayable evidence, explicit assumptions and a precise scope.

**Status** · Architecture and roadmap for review. There is no released verifier, verified Rust compiler or production assurance claim. The [worked example](docs/first-profile.md) includes a small executable design check.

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

The first consumer is an offline command-line tool. No Linura or Evolunor installation, account, policy, data format, repository, service or AI model is required. Other consumers use the same public contracts.

## Try the design example

Run `python3 examples/check_design.py` with Python 3.10 or newer. It exercises the finite example and adverse cases in the proposed decision rules. It reads no project code, invokes no prover and issues no verification results.

[Apache License 2.0](LICENSE)
