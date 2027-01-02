# 0104 · Compare a G1 withdrawal matrix with R0 replay reports

> **Current cross-reference.** S4.2 applies the [coverage plan](0028-release-coverage.md) within each frozen scope. A complete snapshot still leaves S4.4 authorization to a separate decision.

## Decision

Use the [existing S4 plan](0028-release-coverage.md) to compare a
specific extension with [G1 withdrawal](0073-platform-premise-withdrawal.md)
and an unrelated [R0 comparison](0043-reproduction.md). Keep all seven
release gates and Q01 through Q21 pending. A summary of a decision,
case count or claimed platform action from the submitter cannot stand
in for any of the inputs.

The [reader](../../tools/release_guard.py) accepts one consumer-selected
revision, one inventory and a pinned plan. Each selected environment
and policy pair must cover both CPU simulations separately. The plan
binds the current G1 sources, Lean pins, launch configuration, approved
simulation scope and complete control corpus. The artifact is the
SHA-256 of the current `lean/Workgroup.lean` bytes. A file from an
unrelated profile cannot serve as this source.

For the plan's `context`, call `configurations(source_bytes, inventory,
r0_plan, packet_digest)` in a trusted checkout. Use each returned
`pins` mapping with the reviewed revision, environment and policy
digests. The replay plan digest in that mapping binds the G1 scope,
control corpus, independent R0 plan and packet pins. Include every
required case and gate in each scope. Preserve the consumer's input and
procedure pins. For the two simulation controls, hash the corresponding
ASCII observation strings from `observations` without a newline to obtain
the expected result. The ordinary S4 coverage reader compares separately
collected observations to those expectations.

- Q13 records a fingerprint of the original request and historical
  output. The reversed historical batch must agree without observations.
- Q20 records a fingerprint of the complete two-slot trial and results.
  Losing the third slot withholds only the larger simulation.
- The independent R0 inputs retain both full reports and the reference
  packet for comparison. Changes to statements, audits and decisions
  remain visible per entry even if the G1 observations agree.

## Offline use

Keep protected reference pins separate from submitted observations.
Use a stable checkout and private immutable input files. Run the
following command with the two replay snapshots and original proof
packet from the independent R0 comparison.

```sh
python3 -I -B tools/release_guard.py plan.json observations.json evidence.json before.json after.json proof.json \
  --revision "$commit" --source lean/Workgroup.lean --inventory "$inventory" \
  --expect-plan "$release_plan" --expect-r0-plan "$r0_plan" --expect-packet "$packet_digest"
python3 -I -B -m unittest discover -s tests -p test_release_guard.py
```

The [tests](../../tests/test_release_guard.py) construct a synthetic
two-scope example with the actual G1 source. They also exercise missing,
duplicate and changed evidence, mixed policies, withdrawals, unexpected
source files and interrupted input replacement.

Well-formed comparisons exit 5 with `ready=false` and
`qualification=INCONCLUSIVE`. Inspect both `coverage.gaps` and
`unrelated.gaps`. Missing or contradictory observations remain visible
even when the total count is correct. Invalid or changing inputs exit 2
without a report. Discard interrupted output. Reading the inputs twice
does not guarantee an atomic snapshot.

## Limits

The Python diagnostic executes no recorded procedures. It relies on
the existing G1 reference model and the trusted local checkout. It
does not authenticate the revision, environment, policy, host
independence, freshness or ordering of submitted reports. Fabricated
matching reports can agree. Run the existing independent Lean checks
and offline proof replay separately. Nothing here authorizes a release,
hardware observation, platform action or change to admission.


## Retained output migration

The current reader also requires the separate procedure outputs described in [ADR 0028](0028-release-coverage.md). Recheck this file alongside the other inputs before emitting a snapshot. Older reports supply no retained output evidence.
