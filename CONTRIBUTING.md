# Contributing

Pick a [roadmap item](ROADMAP.md) or open a small proposal with an example. For a suspected false acceptance or security problem, follow [private reporting](SECURITY.md).

## Local checks

Use Python 3.10 or newer. For the full build use Linux x86-64 with a GNU toolchain, including WSL2 on Windows. Start with a trusted checkout, `rustup`, a C linker, `curl`, GNU `tar` and `zstd`. Replay requires Linux Landlock ABI 3 or newer and libseccomp.so.2. Check kernel support on WSL2. Make is optional.

```sh
make bootstrap
make check
```

Run `bootstrap` once with network access and again when a compiler pin changes. It installs the [recorded build tools](docs/engineering.md#offline-build) under your user account. If you used the earlier S0.3 draft, run bootstrap again to populate the verified Lean archive cache. Allow temporary disk space for a copy of the archive and an unpacked distribution. Disconnect before `check` to reproduce the offline run. A missing tool fails the build.

Without Make, use `python3 -I -B tools/repository.py bootstrap` and `python3 -I -B tools/repository.py check`. For a Python-only review on any platform use `make design` or `py -3 -I -B tools/repository.py design` on Windows. Report that narrower result explicitly.

| Make target | Python subcommand | Purpose |
| --- | --- | --- |
| `make doctor` | `doctor` | Show the interpreter and check the minimum version and checkout layout. |
| `make docs` | `docs` | Check internal links, roadmap references, design obligations and generated status. |
| `make test` | `test` | Run [tooling regressions](docs/tooling-tests.md), [evidence format vectors](docs/evidence-format.md#byte-vectors), arithmetic and decision examples. |
| `make design` | `design` | Run both `docs` and `test` without installing compilers. |
| `make bootstrap` | `bootstrap` | Install the pinned Rust and Lean tools with network access. |
| `make check` | `check` | Run `design`, format and lint checks, Rust tests, the offline corpus, model replay, [source correspondence](docs/decisions/0006-source-correspondence.md) and rejection cases. |
| `make benchmark` | `benchmark` | Measure the [offline suite](docs/decisions/0013-replay-measurements.md). Use `benchmark --runs N` with the Python driver for repetitions. |
| `make proofs` | `proofs` | Export and check the [M0 packet](docs/engineering.md#offline-model-replay) in `target/m0-proof-terms.json`. |
| `make verify` | `verify` | Replay the saved M0 packet offline without the proof producer. |
| `make plan-source` | `plan-source` | Derive the [source obligations](docs/decisions/0007-source-decisions.md) with rustc and no proof packet. |
| `make verify-source` | `verify-source` | Replay the saved terms and report an experimental decision for each exact R0 source unit. |
| `make status` | `status` | Refresh the status page and local badges. Inspect and commit the diff. |

The [offline schedule](docs/offline-schedule.md) covers all eight groups. Use
`LINURA_VERIFY_JOBS=1 make check` to limit compilation to one scheduled job.
Use the [FIFO forecast](docs/predictive-integration.md) to investigate integration
conflicts while required checks run. A discard notice means main or the
queue moved. Continue draft work and rely on the next forecast for diagnostics.
Only the required verification and independent review can qualify the actual revision.

Use the [local evidence guide](docs/decisions/0009-local-evidence.md) to retain a checked packet, repeat a run without its producer or share one proof attempt across restarts.

### Editor diagnostics

VS Code offers the same commands under **Tasks → Run Task**. The default build task runs `check`. Use a trusted checkout before running any task. In WSL, open the folder inside WSL. Extension recommendations are optional.

For I9 [editor diagnostics](docs/decisions/0083-editor-diagnostics.md), run the A5 fixture with its matching source inspector.

```sh
python3 -I -B tools/extract.py profiles/a5 --profile a5 --entry minimum --diagnostics editor
```

A successful inspection prints the graph. Omit `--profile a5` to see the default A4 inspector reject this fixture with `UNSUPPORTED` on stderr. Display a location only after checking the selected workspace, exact document bytes and UTF-16 position. Discard stale diagnostics. Editor output carries no verification authority.

For direct access to source verification, see the [offline CLI and library](docs/decisions/0008-offline-interface.md). The full check compares their output in a temporary checkout without the producer and requires the release qualification command to withhold approval.

## Review

Follow the [delivery order](ROADMAP.md#delivery-order). Look up the [canonical identifier](ROADMAP.md#identifier-inventory) and check existing assignments before naming new work. Prefer one primary milestone in a new title, for example `A8 · Check indexing at the end of a slice`. A legacy title alone never blocks a change. Retain the original branch, queue position and evidence history through any authorized title update. List related milestones, layers L1–L10, cases Q01–Q21 and gates V1–V7 only where applicable.

Record one primary engineering category W1–W7, optional secondary contributions and [measured effort or unknown](docs/decisions/0109-obligation-priorities.md) separately from verification evidence. Count the time once. Only historical effort fields map A–G to W1–W7 in order. Preserve development track names, scoped claims such as `credit.M0.D`, lowercase artifact versions and existing records. Allocation targets guide planning and never determine FIFO order.

Identify the requirement, source and configuration, proof obligation, acceptance and rejection checks, replay command, remaining assumptions and qualification impact. Review this chain again after corrections. Preserve earlier evidence history and invalidate results on revision changes.

Choose the largest coherent outcome that can be tested and reviewed independently. Inspect active owners and existing abstractions. State the missing guarantee, prerequisites, real callers, reusable semantics and a falsifiable completion criterion. Include closely related proofs, Rust correspondence, negative controls, resource checks, replay, documentation and measurements where applicable. Explain what remains open and why. A small correction or isolated dependency can be complete. Repeated examples or fragments must not inflate progress. Size alone never blocks a change.

Keep design, implementation, finite experiments, model proofs, checked Rust correspondence, native execution, physical evidence, independent reproduction and production qualification distinct. Record the exact limits on each claim. The [I15 observation format](docs/decisions/0135-engineering-progress.md) is optional. Give a shared outcome one stable identity across contributions. Report unknown evidence explicitly.

Keep one concern per change. Include the affected requirements and a failing case where possible. For a change to semantics, trust, a public interface or a required dependency, explain the alternatives and consequences in a short [decision record](docs/decisions/0001-replay.md). Routine edits do not need one.

The [design registry](contracts/claims.json) records planned obligations. Update the contract and registry together when their meaning changes. Preserve IDs for unchanged claims. Introduce a new revision for changed meaning. Run `make status` and review what changed. Generated counts cannot establish proof or release status.

PR checks run separately on the submitted commit and GitHub's proposed merge. The check for `main` runs after a push. Record the commit you actually tested and distinguish local results from CI. If either revision changes, check the new revision before relying on earlier results. A required check that did not run is still open.

In the automated queue, the author hands a tested draft to the internal reviewer. The reviewer improves it, fixes findings and validates the draft. The merger alone performs mechanical synchronization, marks it ready and monitors final CI and independent review together on the exact integrated head. Any revision change invalidates both. Return substantive conflicts and defects to the reviewer without losing FIFO position. Merge serially and verify the exact landed revision on `main` before the next merge. No self-approval or bypass of failed checks is permitted.

Internal reviewers independently check completeness, generality, reusable scope, adversarial behavior, performance and reproducibility. Retain the established review passes and repeat affected checks after edits. Improve the assigned scope or return out-of-scope work to its owner. The merger compares the stated outcome and residual gaps with current evidence, returning substantive defects for repair. Neither role can replace independent final review.

Reviewers should trace a representative claim back to its specification and try a counterexample. Check that evidence for another build, a weaker statement or an earlier policy cannot pass. Changes to the proof checker or its trust assumptions need independent review.

The [engineering guide](docs/engineering.md) describes the dependency inventory and when new tools enter the build.
