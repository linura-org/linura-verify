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
| Lean 4.37.1 | M0 semantics, model proofs and fixture checks | [Release pin](../lean-toolchain), [Linux archive digest](../tools/lean-linux.sha256) and [upstream licensing](https://github.com/leanprover/lean4/tree/v4.37.1). No Lake packages or plugins. |
| Clang and LLD 23.1.3 | [Buffer ABI](decisions/0078-buffer-abi.md) build only | Both ship in the pinned Linux Lean archive. Verify [individual digests](../tools/buffer_abi.py) and review the archive’s `LICENSES` file (Apache 2.0 with LLVM exceptions) on upgrades. The GNU host provides startup objects, glibc and `libgcc_s`. |
| Replay isolation | Linux Landlock ABI 3 or newer and the host `libseccomp.so.2` with clone3 support | [Worker controls](decisions/0005-model-replay.md#isolation-and-disagreements). Use the distribution security updates for the kernel and libseccomp. No fallback to unrestricted replay. |
| Host tools | Linux x86-64, glibc, system linker and C toolchain. Setup also uses rustup, curl, GNU tar and zstd. | Hosted checks use Ubuntu 24.04. Record the runner image and compiler versions. Local installations must supply the host tools. |

The [research survey](research.md) lists experiments. Selecting a new build dependency requires reviewing its provenance, license, transitive requirements, offline availability and effect on the [trusted computing base](../ARCHITECTURE.md#trusted-computing-base). Keep untrusted producers outside the checker.

## Offline build

[Install the pinned releases](../CONTRIBUTING.md#local-checks) from a reviewed checkout. The [build driver](../tools/native.py) separates installation and checking.

1. `make bootstrap` asks rustup for the exact GNU/Linux toolchain, including Clippy and rustfmt. It downloads the [Lean release](https://github.com/leanprover/lean4/releases/tag/v4.37.1) over HTTPS to a temporary file, checks the pinned SHA-256 and publishes the verified archive in `~/.cache/linura-verify/`. A second bootstrap checks the existing file before reuse. If the digest differs, move the suspect file aside and run bootstrap again from a reviewed checkout.
2. `make check` hashes the complete archive as it copies it into private staging. [I14 cold consumers](decisions/0101-cold-consumers.md) can use a sealed anonymous file on Linux for selective extraction. The full build uses a private temporary directory. Extraction begins only after the digest matches. It never executes tools from a previously extracted Lean directory. The build stages the Cargo manifest, lockfile and source files from `crates` and `lean` separately from local build outputs. The Cargo home, target directory and Lean module path are fresh. Frozen resolution rejects missing or stale lockfiles. The workspace check binds the package, manifest, Rust 2024 binary, entry path and test setting.
3. Python checks the staged [arithmetic fixtures](../contracts/arithmetic-v1.json) for duplicate keys, fractional and exponent notation, and non-finite numbers. The [Rust driver](../crates/arithmetic-fixtures/src/main.rs) runs once in debug mode and once in release mode. A separate test deliberately overflows a byte in each profile. If either build wraps instead of panicking, the check fails.
4. The [Lean model](../lean/M0.lean), [arithmetic specification](../lean/Arithmetic.lean), [closed examples](../lean/M0Tests.lean) and [fixture adapter](../lean/ModelFixtures.lean) compile with warnings treated as errors. The build also compiles the [model proofs](first-profile.md#lean-model-proofs) from source in the fresh module directory. Lean prints the axiom dependencies of both claim records and the counterexample for review. This diagnostic output grants no authority. The [adapter tests](../lean/FixtureTests.lean) check malformed inputs and fault order. They also reject changed trees with identical outputs and a valid witness that differs from the one in the theorem. For every input, the [Lean corpus](../lean/Corpus.lean) evaluates both typed programs and checks the returned bytes against the natural-number specification. An arithmetic failure aborts the run.

The [A1 inventory experiment](decisions/0012-entry-inventory.md) runs separately during `make check`. It stages the reviewed extension files from `profiles/a1`, replays their proofs alongside the two original entries and compares a separate stream ordered by function. A1 uses the same pinned tools and isolation rules.

For the original arithmetic fixtures, the raw outputs of Rust and Lean must match the Python examples at every byte. The first mismatch reports the function, inputs and both results. An extra byte or a truncated stream fails even when all compared values agree.

For inputs `a` and `b` in ascending order from 0 to 255, byte `2 × (256 × a + b)` holds the result of `credit`. The following byte holds `remaining`. Each stream has 131,072 bytes, with no header or terminator. The SHA-256 of the raw stream for these two contracts is `c9639c43ec16bac5c97d6b67fe0fadb56787eae89112ef2681ecddebf9182df9`. It has no role in admission.

The build stops a fixture writer at the first byte past the stream limit. It also rejects partial output, a failed exit after a complete write and commands that exceed 120 seconds. Compiler version output is capped at 4 KiB and Cargo metadata at 1 MiB. These limits apply to the build harness. They do not specify verifier resource budgets.

For a cold run, use a clean checkout and a fresh Rust installation and an empty Lean archive cache. Disconnect after setup, run `make check` and compare the three digests. Repeat with the installed toolchains. Every run discards build outputs and starts with an empty Cargo home. CI performs separate builds for the PR head and proposed merge. The [workflow](../.github/workflows/ci.yml) uses the hosted runner’s privileges only to isolate networking and drop back to the runner account before invoking the full check. The local command runs as the caller and does not create a network namespace.

See the [build decision](decisions/0004-offline-build.md) and [threat model](../SECURITY.md#build-threat-model). The expected reproducible result is the corpus. Machine code, intermediate files and host tools may differ.

## Offline model replay

After `make bootstrap`, disconnect and run the following from the repository root.

```sh
make proofs
make verify
```

`make proofs` generates and checks the three [M0 proof terms](decisions/0005-model-replay.md) before atomically replacing `target/m0-proof-terms.json`. A failure before replacement leaves any older packet intact. A failed directory sync after replacement requires a fresh check. [Stored replay](decisions/0009-local-evidence.md) keeps immutable proof bytes and replay records separately. `make verify` reads that saved file and rebuilds the consumer in an empty directory. It checks the pinned Lean archive and compiler version, then replays the supplied bytes. A missing, changed or invalid packet never triggers regeneration. A different proof can pass only if it proves the same local goals under the same policy. To repeat the experiment on a second prepared checkout of the same revision, copy only the JSON packet into its `target` directory.

`make check` leaves the saved packet untouched. It exports a temporary packet, checks all three terms and runs the rejection tests. It then deletes the build, including the extracted compiler. A second run calls `python3 -I -B tools/repository.py verify` in a fresh directory with only the driver and isolation scripts, Lean pin and archive digest, reviewed model and consumer modules, and the packet. It reuses the verified archive cache and needs no Rust files, Python examples or producer modules. The driver adds the [source consumer inputs](decisions/0006-source-correspondence.md) to that checkout, removes the temporary packet and runs `plan-source`. It restores the packet, runs `verify-source` and checks that both commands derived [identical plans](decisions/0007-source-decisions.md). It checks the M0 packet again before composing each claim with its source mapping. Each cold command has a 600 second deadline.

Each run reports the transitive axioms for each root. The two claim records cover domain, totality, safety, functional correctness and absence of effects. The third root refutes safety for the deliberately faulty guard. The model inventory applies to M0 only. For the two Rust files, run `make verify-source` after `make proofs`. The [source report](decisions/0006-source-correspondence.md#reading-the-result) binds both proofs to the checked inputs. This command needs the pinned rustc installation and rustup. It runs without Cargo, rustfmt or Clippy. See the [decision record](decisions/0005-model-replay.md) for limits and remaining qualification work.

## Status and evidence

[STATUS.md](../STATUS.md) reports the design inventory, including experimental replay coverage and outstanding qualification work. It is reproducible from the registry and design tables. The CI badge links to the workflow on `main`. A branch's check results belong to its PR. A missing workflow result carries no assurance.

Use the [I12 queue overlap scan](queue-overlap.md) to review shared paths, stacked changes and competing decision numbers across open PRs. Its parallel preparation mode checks independent later heads against the same main. Refresh it after every change to the queue or main.

The registry records the dependencies among proposed claims. The trust entries identify assumptions to audit. They grant no authority. Its design-only format rejects proof or release promotions. The evidence format in S0 must bind a claim to the exact artifact, configuration, semantics, dependencies, checker, policy and reviewed proof before any such promotion.

The [I16 review diagnostic](decisions/0091-independent-review.md) checks provenance for a specific revision. Use the [authenticated publication time](decisions/0146-review-clocks.md) for a new completion observation. Preserve historical timing records. A title edit changes no source identity. A new commit, including a synchronization commit, needs fresh review and verification. [I15 pipeline measurements](decisions/0103-pipeline-latency.md) report observed timing. W1–W7 allocate engineering effort, separate from the eight [I10 verification groups](offline-schedule.md). Neither timing nor allocation changes the merge order.

## Replay measurements

Each full check records one [I1 sample](decisions/0013-replay-measurements.md). Use `python3 -I -B tools/repository.py benchmark --runs N` to repeat the same native suite and compare like operations. Keep the samples with the tested revision. They have no admission authority.

## Build milestones

| Stage | Add when the capability exists | Evidence required |
| --- | --- | --- |
| S0 | Reproducible `bootstrap` for pinned Rust and Lean tools, format and lint checks, dependency review and lockfile checks. | Rebuild in a clean directory. Account for every downloaded input. Validate caches against a cold build. |
| S1 | `verify` for independent kernel replay, transitive axiom audit and proof coverage by requirement. | Reject placeholders, wrong statements and unapproved assumptions. Reproduce failures as named counterexamples. |
| S2 | Source mapping and artifact identity checks, property tests, parser fuzzing and differential tests. | Show which source changes invalidate each proof. Keep results for unsupported inputs visible. |
| S3 | `benchmark` for cold and incremental costs, resource limits, fault injection and recovery. | Record the platform, workload and budgets before comparing versions. Compare incremental decisions with full replay. |
| S4 | Planned qualification of the S4.1 support matrix and budgets, with dependency audits, SBOM, signed provenance, reproducible packaging and rollback. | S4.2 requires independent review of Q01–Q21 and [V1–V7](qualification.md#4-reliability-and-performance) at the exact revision. Demonstrate operations under S4.3 before scoped S4.4 authorization. |

Introduce toolchain, test coverage, replay, security, reproducibility, platform and release indicators only when the corresponding reports exist. Each indicator should link to the specific evidence and identify the scope. Keep detailed results and architecture counts on the status page. Reserve README badges for project status, license and check results.

Work on [checker assurance](../ROADMAP.md#expansion-tracks) includes proving the admission invariants and evaluating an independent kernel. Keep the trusted base and any shared dependencies visible when comparing checkers.
