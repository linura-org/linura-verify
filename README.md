# Linura Verify

[![Stage: design](docs/badges/stage.svg)](STATUS.md)
[![License: Apache 2.0](docs/badges/license.svg)](LICENSE)
[![Proof replay: experimental](docs/badges/proofs.svg)](docs/engineering.md#offline-model-replay)
[![Production: unqualified](docs/badges/production.svg)](docs/qualification.md)
[![CI on main](https://github.com/linura-org/linura-verify/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/linura-org/linura-verify/actions/workflows/ci.yml)

Linura Verify is a proposed offline proof checker for Rust. Its goal is to let you check a component against your own specification, even if someone else wrote the code and supplied the proof.

The [architecture](ARCHITECTURE.md) and [roadmap](ROADMAP.md) are under review. Lean checks [proofs for two byte arithmetic models](docs/first-profile.md#lean-model-proofs). CI compares both models with Rust and Python on every byte pair. You can [replay the saved proof terms offline](docs/engineering.md#offline-model-replay). The full build checks [source correspondence](docs/decisions/0006-source-correspondence.md) and reports [one experimental decision per function](docs/decisions/0007-source-decisions.md). [Release qualification](STATUS.md) is pending.

## Verification scope

Consider a meter that stops counting at 255. Adding 10 to 250 should give 255. The arithmetic rule is simple, but a Rust implementation that adds the two bytes before checking the limit can overflow.

The first release will check that the arithmetic model satisfies the rule for every input and that the Rust function implements that model. If that connection is missing, the result for the source is `INCONCLUSIVE`. A claim about the compiled binary [requires further evidence](ARCHITECTURE.md#compilation-and-composition).

Inspect the [Rust call graph](docs/decisions/0019-rust-extraction.md) of a multi-module byte program with `python3 -I -B tools/extract.py profiles/a4 --entry twice`. The command reads source without building it. Add [`--diagnostics editor`](docs/decisions/0083-editor-diagnostics.md) for a crate-relative file and UTF-16 position when available.

Use `--profile a5` to inspect [mixed scalar signatures](docs/decisions/0020-scalar-signatures.md), including signed and unsigned integers through 128 bits. With `--profile a6`, inspect [early returns and fallthrough](docs/decisions/0026-guarded-returns.md) in the same scalar language.

The full offline check also [lowers scalar calls](docs/decisions/0021-scalar-lowering.md) and verifies that the typed stack program preserves results and arithmetic faults.

Compare [contract revisions across targets](docs/decisions/0022-checked-comparisons.md) with `python3 -I -B tools/verify.py diff profiles/i4/before.json profiles/i4/after.json`. Add `--check-implication` for fresh Lean checks in both directions. To check the accompanying source trees and stack images, follow the [historical implementation example](docs/decisions/0023-historical-implementations.md).

## Run the example

The example requires Python 3.10 or later. Run it from the repository root.

```sh
python3 examples/check_design.py
```

The [example](docs/first-profile.md) tries all 65,536 byte pairs. Look for the reversed input counts. Swapping the arguments changes **zero** results for addition and **65,280** for clamped subtraction. The script also tests incomplete evidence across two build targets. It runs Python models only.

For the two reviewed Rust functions, the [offline interface](docs/decisions/0008-offline-interface.md) can plan the checks, replay a local proof packet, explain a result and compare two runs. The [local policy guide](docs/decisions/0010-local-trust.md) explains how to revoke a checker and recover stored evidence. Use `python3 -I -B tools/verify.py --help` to see the commands.

The [release coverage example](docs/decisions/0028-release-coverage.md) compares observations across two synthetic scopes. All release gates remain pending.

## AI-assisted development

**AI proposes implementations and proofs. A deterministic verification system decides whether those proofs are valid.**

The [workflow diagram](ARCHITECTURE.md#ai-assisted-development) shows where AI can help write and repair proofs. Proof checking itself requires no AI service, network connection, Linura or Evolunor.

## Documentation

- [Verification layers](ARCHITECTURE.md#verification-layers) and [limits of verification](ARCHITECTURE.md#limits-of-verification)
- [Proof bundles and replay decisions](docs/admission.md)
- [Release criteria and recovery procedures](docs/qualification.md)
- [Research and tool choices](docs/research.md)

## Contributing

Run `make bootstrap` once on Linux x86-64, then `make check` before opening a pull request. The [contributor guide](CONTRIBUTING.md) covers Python, Windows and VS Code. Report suspected soundness or security issues [privately](SECURITY.md).

## License

[Apache License 2.0](LICENSE)
