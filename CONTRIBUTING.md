# Contributing

Pick a [roadmap item](ROADMAP.md) or open a small proposal with an example. For a suspected false acceptance or security problem, follow [private reporting](SECURITY.md).

## Local checks

The current checks need Python 3.10 or newer and only its standard library. From the repository root run `make check` or `python3 -I -B tools/repository.py check`. On Windows use `py -3 -I -B tools/repository.py check`. No bootstrap or package installation is necessary.

| Make target | Python subcommand | Purpose |
| --- | --- | --- |
| `make doctor` | `doctor` | Show the interpreter and check the minimum version and checkout layout. |
| `make docs` | `docs` | Check internal links, roadmap references, design obligations and generated status. |
| `make test` | `test` | Run tooling regressions, [evidence format vectors](docs/evidence-format.md#byte-vectors), arithmetic and decision examples. |
| `make check` | `check` | Run all read-only checks. |
| `make status` | `status` | Refresh the status page and local badges. Inspect and commit the diff. |

VS Code offers the same commands under **Tasks → Run Task**. The default build task runs `check`. Use a trusted checkout before running any task. In WSL, open the folder inside WSL. Extension recommendations are optional.

## Review

Keep one concern per change. Include the affected requirements and a failing case where possible. For a change to semantics, trust, a public interface or a required dependency, explain the alternatives and consequences in a short [decision record](docs/decisions/0001-replay.md). Routine edits do not need one.

The [design registry](contracts/claims.json) records planned obligations. Update the contract and registry together when their meaning changes. Preserve IDs for unchanged claims. Introduce a new revision for changed meaning. Run `make status` and review what changed. Generated counts cannot establish proof or release status.

PR checks run separately on the submitted commit and GitHub's proposed merge. The check for `main` runs after a push. Record the commit you actually tested and distinguish local results from CI. If either revision changes, check the new revision before relying on earlier results. A required check that did not run is still open.

Reviewers should trace a representative claim back to its specification and try a counterexample. Check that evidence for another build, a weaker statement or an earlier policy cannot pass. Changes to the proof checker or its trust assumptions need independent review.

The [engineering guide](docs/engineering.md) describes the dependency inventory and when new tools enter the build.
