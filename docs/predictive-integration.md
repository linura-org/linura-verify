# Predicting a sequence of squash merges

I12 forecasts integration conflicts and build failures. Only fresh verification of the actual revisions can satisfy the [integration checks](engineering.md#status-and-evidence).

Use the [local predictor](../tools/predict_integration.py) to find conflicts,
overlapping edits and cheap integration failures while the earlier pull
requests run through review and CI. The output is advisory. It never grants
eligibility, updates a branch, changes a workflow or replaces a required check.

## Run offline

Use a trusted complete local repository, Python 3.10+ and Linux Git with
`merge-tree --write-tree` support. The predictor uses the system Git. Obtain
the queue order, base commit and exact reviewed head commits independently.
Each full local ref must already point at the expected commit. The predictor
does no fetching. Check that the local refs represent the intended PRs and
the current remote base separately.

Here is a two-candidate example for local branches `first` and `second`.
Set the three shell variables to the expected full commit IDs from the review.
The order of the `--candidate` arguments specifies FIFO order, independent of
the numbers. Omit `--requires` for unrelated changes.

```sh
python3 -I -B tools/predict_integration.py --repo . \
  --base refs/heads/main "$base_sha" \
  --candidate 17 refs/heads/first "$first_sha" \
  --candidate 23 refs/heads/second "$second_sha" \
  --requires 23 17 --preflight
```

Repeat `--requires PR EARLIER_PR` for each known in-queue prerequisite.
Up to 100 distinct candidates are supported. Ref names must begin with
`refs/` and use ASCII letters, digits, dot, underscore, slash or hyphen.
Use full lowercase object IDs. For an executable example without any existing
candidate branches, run the disposable [Git fixtures](../tests/test_predict_integration.py).

```sh
python3 -I -B -m unittest discover -s tests -p test_predict_integration.py -v
```

## Read the result

Exit 0 prints a JSON record marked `predicted`. The queue lists the pinned
refs, commit and tree IDs, numbers and dependencies. Each step reports the
parent tree, candidate head, merge base, overlapping paths and resulting tree.
The last tree includes the whole prefix in order. The `prediction` digest
identifies this exact ordered report, including any requested preflight.
Keep paths and revision metadata private when appropriate.

A clean merge can still break another change. Review the overlap list, which
intersects each candidate's paths since its merge base with those of earlier
candidates. Renames contribute both names. Inspect semantic dependencies
separately. The tool cannot infer dependencies between independent histories.

Exit 1 with `blocked` means the queue did not finish. Inspect `failure` and
the last attempted step. A conflict names the unresolved files. A bad pin,
unrelated or ambiguous history, reversed dependency, empty squash, missing
object, unsupported repository, Git failure or preflight problem also stops
the run. Discard all provisional steps on a blocked run. Usage errors exit 2.

## Scope of the prediction

Git reads the source object store through an alternate in a disposable bare
repository. It uses no source checkout, index, custom merge drivers or hooks.
For each step it writes the merge tree and constructs a temporary commit whose
only parent is the previous base. A later stacked change can therefore conflict
even after its prerequisite has been squashed. Synthetic commits and new
objects disappear with the temporary directory. Only the predicted **tree**
can be compared with the tree of the actual squash.

`--preflight` runs Git's diff whitespace and conflict-marker check, detects
duplicate decision numbers and parses UTF-8 Python files as syntax trees at
each step. It reads regular Python blobs up to 1 MiB and reuses parsing only
for identical blobs in that invocation. It never imports candidate modules,
runs their scripts or dispatches CI. These static checks cannot establish
buildability, test results or proof validity.

The predictor compares local pins before and after the run. A later push,
merge, dependency change or reordering requires a new prediction. After each
real squash, compare its actual tree with the predicted prefix and restart
the remaining queue at the new base commit. Git versions, attributes and
hosted merge behavior can differ. Always follow the
[review workflow](../CONTRIBUTING.md#review) for the actual head and proposed
merge, including all required fresh checks, even when the trees match.

## Automatic queue report

The [forecast workflow](../.github/workflows/forecast.yml) requests one
standard Linux runner when main push CI starts on a public repository. It
runs the trusted main revision, reads all pages of open PRs with a read-only
token and processes up to 100 same-repository heads in numerical order.
The predictor receives no token. A fork or alternate base blocks prediction
for the affected prefix. Missing checkout refs, Git failures and failed
preflight checks stop the job. The wrapper compares the live queue and main before and
after prediction. Any later change invalidates the report as well.

The [publication decision](decisions/0099-forecast-freshness.md) separates
confirmed queue drift from workflow failures. The [capture script](../tools/forecast_snapshot.sh) holds the queue report,
including any conflict warning, until the build result is also available.
The [capture validator](../tools/forecast_freshness.py) checks every page
and compares the complete ordered list of PR numbers, source repositories,
branches, exact commits and target branches. Every observation checks the
expected main commit. A digest of the initial canonical list detects local
input changes independently of live queue movement.

A branch created after checkout may be absent from local tracking refs.
The wrapper refreshes all public branch refs atomically between two
validated captures, without passing the read token to Git. It checks
the checkout again before prediction. A full final page requires an
empty next-page response. Failed fetches, incomplete pagination and
missing refs under an unchanged snapshot stop publication.

| Outcome | Workflow behavior |
| --- | --- |
| The snapshot still matches | Publish the queue and build reports together. They may describe an empty queue, a blocked prediction or a completed prediction. |
| A valid observation shows another main or queue | Emit a discard notice and withhold both reports. If detected before the build, skip provisioning and the build. |
| A read, prediction process, integrity check, provisioning step or build fails | Fail the workflow. A later queue change cannot turn that failure into a discard. |

A draft opening midway through a combined build, even beyond the first
pair, invalidates the whole observation. Continue preparing drafts and use
the next main forecast for fresh diagnostics. The workflow samples the API
at boundaries. It cannot observe a change reversed between reads, or hold
a lock on the remote refs. The [workflow tests](../tests/test_forecast_freshness.py)
exercise the shell with local API responses, including valid-looking
responses from a failed process.

Successful workflow completion can mean a discard. No workflow consumes
a report or notice as evidence. Reserve the
oldest PR, resolve any conflicts, verify current head and merge commits, and
obtain independent final review. Recheck the actual squash parent and tree
and wait for passing main CI before merging another PR.


## Predictive build

In the same advisory workflow, the trusted main driver independently predicts
the **first two** open PRs in FIFO order. Later conflicts do not enter this
two-head prediction. With a clean pair it runs the combined tree through
`make check`. The [snapshot tool](../tools/predict_build.py) reads Git objects
directly, rejects special files and unsafe paths, and checks regular file
contents and modes before and after the run. The temporary source directory
has no Git metadata. The prediction digest binds the base, ordered heads and
trees. The live queue and main must still match before reporting.

The advisory build has a 25-minute limit for the entire isolated
`make check`, including design checks before the native sample. Two local
four-CPU trials of projected trees spent about 23–24 seconds on design and
885–887 seconds on the native suite. Both exceeded the former 15-minute
limit. These observations describe those trials only. The 35-minute
workflow job cap also covers checkout, queue prediction, toolchain setup
and the final freshness check. Timing out at either level invalidates the
forecast. The separate [required checks](../.github/workflows/ci.yml)
keep their own deadlines.

Only main provisions the pinned toolchains. Before running the isolated build, the workflow verifies Ubuntu Noble and refreshes the runner's signed apt metadata, requires the exact `bubblewrap=0.9.0-1ubuntu0.3` candidate with package metadata `Origin: Ubuntu`, verifies the installed package version, and fails closed if any prerequisite is absent. There is no fallback package or alternate sandbox. A single anchored provisioning script is reused by the trusted main probe and a separate `pull_request`-only probe; the latter performs no checkout and executes no pull-request code. Per-PR concurrency cannot cancel a main forecast. The probe is advisory infrastructure validation and cannot qualify main or any PR. The [build driver](../tools/forecast_build.py)
requires Linux namespaces and Bubblewrap at `/usr/bin/bwrap`. It runs with
a read-only source tree, isolated scratch storage, no network, no credentials,
no host checkout and no inherited environment. It discards process output
and fails on sandbox errors, changed toolchain pins, timeout or build failure.
The auxiliary runner provides advance warning only. A successful exit cannot
establish what untrusted candidate code checked. Neither the report nor its
files enter main, PR CI, evidence storage or the diagnostic object cache.


## Disposable Ubuntu Noble user-namespace authorization

Ubuntu Noble restricts unprivileged user namespaces through AppArmor. The forecast jobs therefore install one uniquely named, ephemeral profile only after verifying that `/usr/bin/bwrap` is a non-symlink owned by root. The profile grants only `userns create,` to the exact executable path; it does not change a kernel setting, reload global policy, overwrite an existing profile, or authorize candidate code. An EXIT trap unloads the named profile and removes its temporary file after the probe or forecast; the trusted main provisioning and forecast-build commands run in one shell so the policy remains loaded for the isolated build. If any precondition, profile load, Bubblewrap isolation flag, or cleanup step fails, the job fails closed. The pull-request probe remains checkout-free and executes no pull-request code.
