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
| Rust and Lean 4 | Planned from S0 | Select compatible toolchains by experiment. Commit toolchain pins and dependency lockfiles with the first build that uses them. |

The [research survey](research.md) lists experiments. Selecting a new build dependency requires reviewing its provenance, license, transitive requirements, offline availability and effect on the [trusted computing base](../ARCHITECTURE.md#trusted-computing-base). Keep untrusted producers outside the checker.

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
