# Linura Verify

**Linura Verify — The formal verification layer for Rust, with deterministic proof checking and offline Lean proof replay.**

[![Stage: design](docs/badges/stage.svg)](STATUS.md)
[![License: Apache 2.0](docs/badges/license.svg)](LICENSE)
[![Proof replay: experimental](docs/badges/proofs.svg)](docs/engineering.md#offline-model-replay)
[![Production: unqualified](docs/badges/production.svg)](docs/qualification.md)
[![CI on main](https://github.com/linura-org/linura-verify/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/linura-org/linura-verify/actions/workflows/ci.yml)

Linura Verify checks proofs about Rust programs offline. The experimental checker covers two reviewed functions, `credit` and `remaining`. **No profile is qualified for production.** See the [implementation status](STATUS.md) and [limits of verification](ARCHITECTURE.md#limits-of-verification).

## Verification scope

A meter that caps at 255 should report 255 when you add 10 to 250. A Rust implementation can still overflow if it adds the bytes before checking the limit. The checker separates two questions.

- **Does the rule hold?** Lean checks the [M0 model proofs](docs/first-profile.md#lean-model-proofs) for saturating addition and clamped subtraction. The build compares Rust, Lean and Python on all 65,536 byte pairs.
- **Does this Rust code implement the rule?** The experimental [R0 source profile](docs/decisions/0006-source-correspondence.md) checks two exact source files under a fixed interpretation and configuration. It reports [one decision per function](docs/decisions/0007-source-decisions.md). A missing correspondence proof leaves the source claim `INCONCLUSIVE`.

You can [replay proof terms without the producer](docs/engineering.md#offline-model-replay). To claim independent verification, document who reproduced the decisions in [separate clean environments](docs/qualification.md#1-maturity-and-release-evidence). Local replay alone leaves independent reproduction open. Verification of arbitrary Rust or a [deployed binary](ARCHITECTURE.md#compilation-and-composition) remains open.

## Run the example

From a trusted checkout with Python 3.10 or newer, run the [Python example](docs/first-profile.md) and inspect a Rust call graph without compiling it.

```sh
python3 examples/check_design.py
python3 -I -B tools/extract.py profiles/a4 --entry twice
python3 -I -B tools/verify.py --help
```

Swapping inputs changes **zero** addition results and **65,280** subtraction results. The example also tests incomplete evidence across two targets.

The inspector supports [A4 byte calls](docs/decisions/0019-rust-extraction.md), [A5 scalar signatures](docs/decisions/0020-scalar-signatures.md) and [A6 guarded returns](docs/decisions/0026-guarded-returns.md). Use `--profile a5` or `--profile a6` with the matching fixture. Add [`--diagnostics editor`](docs/decisions/0083-editor-diagnostics.md) for source locations. These feature experiments leave R0 unchanged.

For the full build, follow the [Linux x86-64 prerequisites](CONTRIBUTING.md#local-checks). Run `make bootstrap` once with network access. Disconnect, then run `make check`. The [offline interface](docs/decisions/0008-offline-interface.md) supports planning, replay, explanations and comparisons.

## AI-assisted development

**AI proposes implementations and proofs. A deterministic verification system decides whether those proofs are valid.**

The [workflow diagram](ARCHITECTURE.md#ai-assisted-development) shows where AI can help. The consumer controls the statement, assumptions and [admission policy](docs/admission.md). Checking requires no AI service, network connection, Linura or Evolunor.

## Documentation

- [Architecture](ARCHITECTURE.md) defines [verification layers L1–L10](ARCHITECTURE.md#verification-layers). The [roadmap](ROADMAP.md) follows release stages S0–S4 from defining the Rust subset through proof, correspondence, replay and qualification.
- [Development tracks A–J](ROADMAP.md#identifier-inventory) cover Rust semantics (A), ownership and interoperability (B), concurrency (C), resources (D), embedded systems and persistence (E), compilers and binaries (F), hardware (G), AI assistance (H), tooling (I) and verifier assurance (J). Track X covers [experimental research and validation](docs/research.md).
- [Qualification](docs/qualification.md) distinguishes test cases Q01–Q21 from validation gates V1–V7. The [release coverage example](docs/decisions/0028-release-coverage.md) uses synthetic observations. All gates remain pending. Browse the [identifier index](STATUS.md#identifier-index).
- Explore [checked scalar lowering](docs/decisions/0021-scalar-lowering.md), [contract revisions across targets](docs/decisions/0022-checked-comparisons.md), [historical implementations](docs/decisions/0023-historical-implementations.md) and [local policy and recovery](docs/decisions/0010-local-trust.md).

## Contributing

For a manual contribution, run `make check` before opening a pull request. The [contributor guide](CONTRIBUTING.md) covers Python, Windows and VS Code. Report suspected soundness or security issues [privately](SECURITY.md).

## License

[Apache License 2.0](LICENSE)
