# Engineering and dependencies

[Local checks](../CONTRIBUTING.md#local-checks) have a single entry point, `tools/repository.py`. The Makefile and editor tasks are thin wrappers. The check command reads the working tree without installing packages, fetching data or writing status. The CI workflow checks out a specific revision before running the same command.

The [decision on independent replay](decisions/0001-replay.md) explains why proof search and checking are separate. [Agent guidance](../AGENTS.md) applies the same boundary to contributions.

## Dependency inventory

| Dependency | Scope | Update policy |
| --- | --- | --- |
| Python 3.10+ standard library | Current repository checks and examples | Test supported syntax and behavior before raising the minimum. Record the interpreter used. |
| Make | Optional command aliases | Keep the direct Python interface usable without Make. |
| Git and GitHub Actions | Source revision checks in hosted CI | The hosted runner image can change. Record the image and revision for failures. The workflow pins checkout by full commit. Review Dependabot changes against the upstream release. |
| VS Code and recommended extensions | Optional local editing | Keep settings portable. No task runs when a folder opens. |
| Rust 1.101.0 | Rust 2024 fixtures, Cargo, standard library, rustfmt and Clippy | [Toolchain pin](../rust-toolchain.toml), [workspace](../Cargo.toml), [lockfile](../Cargo.lock) and [upstream licensing](https://github.com/rust-lang/rust/tree/1.101.0). No external crates. |
| Lean 4.37.1 | Natural-number specification and byte output | [Release pin](../lean-toolchain), [Linux archive digest](../tools/lean-linux.sha256) and [upstream licensing](https://github.com/leanprover/lean4/tree/v4.37.1). No Lake packages or plugins. |
| Host tools | Linux x86-64, glibc, system linker and C toolchain. Setup also uses rustup, curl, GNU tar and zstd. | Hosted checks use Ubuntu 24.04. Record the runner image and compiler versions. Local installations must supply the host tools. |

The [research survey](research.md) lists experiments. Selecting a new build dependency requires reviewing its provenance, license, transitive requirements, offline availability and effect on the [trusted computing base](../ARCHITECTURE.md#trusted-computing-base). Keep untrusted producers outside the checker.

## Offline build

[Install the pinned releases](../CONTRIBUTING.md#local-checks) from a reviewed checkout. The [build driver](../tools/native.py) separates installation and checking.

1. `make bootstrap` asks rustup for the exact GNU/Linux toolchain, including Clippy and rustfmt. It downloads the corresponding [Lean release](https://github.com/leanprover/lean4/releases/tag/v4.37.1) over HTTPS, checks SHA-256 before extraction and installs it in `~/.cache/linura-verify/lean-4.37.1-linux`. No system installation or default toolchain switch is needed. An existing installation is reused. Remove or move the versioned Lean directory before reinstalling a suspect copy.
2. `make check` requires both installations. It checks compiler versions and runs Cargo with a temporary home and target directory. Frozen dependency resolution rejects a missing or outdated lockfile. The workspace check rejects new packages, dependencies and extra build targets. The check builds Lean’s [arithmetic module](../lean/Arithmetic.lean) into a temporary directory before running the [corpus](../lean/Corpus.lean) against it.
3. The [Rust driver](../crates/arithmetic-fixtures/src/main.rs) runs once in debug mode and once in release mode. A separate test deliberately overflows a byte in each profile. If either build wraps instead of panicking, the check fails. The raw outputs of Rust and Lean must match the Python examples at every byte. The first mismatch reports the function, inputs and both results. An extra byte or a truncated stream fails even when all compared values agree.

For inputs `a` and `b` in ascending order from 0 to 255, byte `2 × (256 × a + b)` holds the result of `credit`. The following byte holds `remaining`. Each stream has 131,072 bytes, with no header or terminator. The SHA-256 of the raw stream for these two contracts is `c9639c43ec16bac5c97d6b67fe0fadb56787eae89112ef2681ecddebf9182df9`. It has no role in admission.

For a cold run, use a clean checkout and fresh compiler installations. Disconnect after setup, run `make check` and compare the three digests. Repeat with the installed toolchains. Every run discards build outputs and starts with an empty Cargo home. CI performs separate builds for the PR head and proposed merge. The [workflow](../.github/workflows/ci.yml) uses the hosted runner’s privileges only to isolate networking and drop back to the runner account before invoking the full check. The local command runs as the caller and does not create a network namespace.

See the [build decision](decisions/0004-offline-build.md) and [threat model](../SECURITY.md#build-threat-model). The expected reproducible result is the corpus. Machine code, intermediate files and host tools may differ.

## Status and evidence

[STATUS.md](../STATUS.md) reports the design inventory, including unproved claims and the scope of current checks. It is reproducible from the registry and design tables. The CI badge links to the workflow on `main`. A branch's check results belong to its PR. A missing workflow result carries no assurance.

The registry records the dependencies among proposed claims. The trust entries identify assumptions to audit. They grant no authority. Its design-only format rejects proof or release promotions. The evidence format in S0 must bind a claim to the exact artifact, configuration, semantics, dependencies, checker, policy and reviewed proof before any such promotion.

## Build milestones

| Stage | Add when the capability exists | Evidence required |
| --- | --- | --- |
| S0 | Reproducible `bootstrap` for pinned Rust and Lean tools, format and lint checks, dependency review and lockfile checks. | Rebuild in a clean directory. Account for every downloaded input. Validate caches against a cold build. |
| S1 | `verify` for independent kernel replay, transitive axiom audit and proof coverage by requirement. | Reject placeholders, wrong statements and unapproved assumptions. Reproduce failures as named counterexamples. |
| S2 | Source mapping and artifact identity checks, property tests, parser fuzzing and differential tests. | Show which source changes invalidate each proof. Keep results for unsupported inputs visible. |
| S3 | `benchmark` for cold and incremental costs, resource limits, fault injection and recovery. | Record the platform, workload and budgets before comparing versions. Compare incremental decisions with full replay. |
| S4 | `qualify` for the published support matrix, dependency audits, SBOM, signed provenance, reproducible packaging and rollback. | Complete the [release gates](qualification.md#4-reliability-and-performance) at the exact revision. Require independent review. |

Introduce toolchain, test coverage, replay, security, reproducibility, platform and release indicators only when the corresponding reports exist. Each indicator should link to the specific evidence and identify the scope. Keep detailed results and architecture counts on the status page. Reserve README badges for project status, license and check results.

Work on [checker assurance](../ROADMAP.md#expansion-tracks) includes proving the admission invariants and evaluating an independent kernel. Keep the trusted base and any shared dependencies visible when comparing checkers.
