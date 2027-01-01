# 0108 · Check which R0 roots a change reaches

> **Current cross-reference.** J18 checks replay selection against the graph. [J17](0068-trust-paths.md) traces the assumptions and dependencies of each claim.

## Decision

The [selector](../../tools/incremental.py) walks reverse edges to
choose proof work. A clean replay may still agree with a missed change
when the new result happens to equal the old one. Check the selection
itself for the [existing R0 experiment](../../tools/q14.py). Keep all
kernel calls, expected selections, clean comparisons, revocation checks,
interruption and negative controls. The new comparison runs after the
trials and cannot authorize reuse.

## Statement

The [Lean model](../../lean/Impact.lean) takes two typed lists of
declarations. Each declaration has a key, local value and ordered list
of role and premise pairs. For an edit, seed a key when its declaration
is absent on either side. Traverse premise-to-caller edges from **both**
generations. For a denial, start at the revoked keys and traverse only
the current generation. A path can have length zero.

The witness lists the visited keys in reverse derivation order. Check that
every item is a seed or has a supporting edge from a later item. This
rules out a cycle justifying itself. Require every seed to appear and
every edge from a listed key to lead to another listed key. The first
condition gives soundness by induction on the list. The latter conditions
give completeness by induction on reachability. Require the projected list
to equal the ordered mandatory roots filtered by witness membership.
`Impact.exactSelection` proves that every accepted projection contains a
key exactly when it is a mandatory root reachable by this relation. The
build audits the typed operations and proofs under the existing
`propext` allowance.

## Mapping and controls

The [adapter](../../tools/impact.py) assigns one integer per distinct
value across the two input graphs by exact byte equality. It uses separate
namespaces for keys and roles. It retains all edges in order. It constructs
a witness from the original declarations without consulting either saved
reverse index. The selected roots come from the actual trace. For a revoked
premise compare the refused roots. For a false clause compare the roots
selected for rechecking before the kernel refusal. A missing or corrupt
index and a lost generation require a full replay, modeled with an empty
prior list. The interrupted trial never returns a selection to certify.

Run `python3 -I -B -m unittest discover -s tests -p test_impact.py` for the
[adapter controls](../../tests/test_impact.py). Run `make check` with
the [pinned tools](../../CONTRIBUTING.md#local-checks) offline. Compare
one and two workers as in the [Q14 procedure](../q14-parallel-replay.md).
Keep the `impact.roots` measurement with the Q14 observations. Its digest
binds each plan and certificate to the trial name. Expect 13 projections
and 16 rejected controls. Toggle one required root per projection. Also
reject a seedless cycle, an omitted seed and an unchanged selection after
an edge role changed. Any missing case, output mismatch or unexpected
axiom stops the build.

## Limits

Trust the extraction of dependencies, choice of mandatory roots, mapping
of the fallback and revocation scenarios, equality interning, JSON
transport, local driver and toolchain. The general theorem covers the
typed predicate. Running it against the R0 history is differential
evidence for the Python implementation. It cannot prove the selector
correct for all inputs or establish that a cached artifact is sound.
The public verifier still requires complete replay. Inventory changes
advance checker identity under the [migration policy](0010-local-trust.md#migration-and-evaluation).
No qualification or policy decision consumes these measurements.
