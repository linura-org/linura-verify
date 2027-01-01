# Compare two fresh builds

This I11 experiment measures repeated compilation. Use the [artifact comparison](compiled-restored-equivalence.md) to check equivalence separately.

Use a stable checkout on Linux x86-64 with the [pinned tools](../CONTRIBUTING.md#local-checks).
Record the revision, commands and successful exit status of the
[I1 series](decisions/0013-replay-measurements.md). Save each raw
`I1 sample` JSON object, including its run number, without the line prefix.
Keep the original log and the two files outside the checkout.

```sh
set -e
out=$(mktemp -d)
git rev-parse HEAD > "$out/revision"
python3 -I -B tools/repository.py benchmark --runs 2 > "$out/series.log"
sed -n 's/^I1 sample //p' "$out/series.log" > "$out/samples"
test "$(wc -l < "$out/samples")" -eq 2
sed -n '1p' "$out/samples" > "$out/first.json"
sed -n '2p' "$out/samples" > "$out/second.json"
python3 -I -B tools/duplicate_builds.py "$out/first.json" "$out/second.json"
```

The [reader](../tools/duplicate_builds.py) uses the checkout containing
the command. Both records pass the [real workload reader](real-workload-records.md),
including cold replay and the Q14 controls. A different reader host is
allowed when both recorded trace rows agree with the recorded host.
Keep both samples on matching measurement environments,
including CPU affinity, physical page count and cache settings. Even a
one-page difference prevents comparison.

Each file must be regular, free of redirects and at most 1 MiB. The reader
rejects duplicate JSON keys, noninteger numbers, nesting beyond 32 levels
and strings over 65,536 encoded bytes. Use two distinct records. Different
paths or whitespace cannot turn one sample into two. The run number is
local to a series, so two separate invocations can both report run 1.

`parallel_runs` must be the integer 1. This covers the enclosing native
suite. When I1 records `suite_workers`, it can be 1, 2 or 3 within measured
CPU affinity. Both runs must report the same `diagnostic_build` mode,
either `compiled` or `individual`. A cache miss with fresh compilation is
eligible. A `restored` mode or absent mode on that harness fails the
comparison. Fresh workspaces do not imply cold operating-system caches.

The command prints one `duplicate-builds` record on success. A rejected
comparison exits nonzero without a result. The ordered `sample_sha256`
values cover the UTF-8 bytes of I1's sorted-key JSON representation of
each input. The report retains the original CPU and wall nanoseconds for
each phase and peak process RSS in KiB. Deltas are second minus first.
Durations and RSS must fit a signed 64-bit integer. Suite totals and RSS
must be positive. Each phase duration must be between zero and the
corresponding suite total. Phases can overlap, so avoid summing them.

Two observations cannot establish a speedup, independence, artifact
equivalence or release qualification. Keep any [budget](decisions/0061-joint-budget.md)
and [cold replay](engineering.md) evidence separately. See the
[decision](decisions/0089-measure-duplicate-builds.md) for scope and trust.
