# 0134 · Check transitive premises of unselected replay roots

## Decision

Extend the [Q14 impact proof](0108-selective-impact-proof.md) with a
consumer-side question. If a mandatory root was outside the selected set,
what can be said about each declaration it currently uses? A correct
selection for a list of edges does not by itself establish that the list
contains the required declarations.

Keep the original reachability predicate and compute a second verdict
requiring both that predicate and a checked input domain. The
[Lean checker](../../lean/Impact.lean) checks each generation separately.
Keys must be strictly increasing and imports must resolve locally. Each
role appears at most once per declaration. Multiple roles may use the same
premise. Keep the existing 256 declarations and 64 imports per declaration
limits. The root set must be nonempty. Roots and revocations are strictly
ordered current keys. The derivation must not repeat a key.

## Statement

Walk from a required root through its current imports, retaining the
declaration and role at each step. This includes the path of length zero.
For an accepted trace, every such path ends at a current declaration.
If the root was unselected, no key on that path is reachable from a seed.
Otherwise reversing the path would put the root in the selection.

The theorem `boundary` separates two conclusions. With no denials,
each declaration exists in the prior table with the same value and
ordered imports. Under revocation the path is disjoint from the denied
keys. A denial trial alone gives no cross-generation equality. Neither
conclusion authorizes evidence reuse. Audit the new roots transitively
under the existing propositional extensionality allowance.

## Checks and limits

Run `python3 -I -B -m unittest discover -s tests -p test_impact.py` for the
[transport controls](../../tests/test_impact.py). Run `make check`
offline for the [real trials](../../tools/q14.py). Keep all thirteen
completed projections, sixteen existing controls and the interruption
test. Add fourteen malformed cases that retain the original reachability
answer and fail the domain check. Exercise both inclusive size limits
together. Also retain a denial with changed prior bytes on an unselected
path. The [adapter](../../tools/impact.py) checks both verdicts and
binds the new cases to `impact.roots`. Follow the existing
[worker comparison procedure](../q14-parallel-replay.md).

Dependency extraction, byte and role interning, root selection policy,
graph acyclicity, transport and tools remain assumptions. The Python
graph checks still reject cycles before replay. No public verifier,
qualification, release gate or cold replay requirement changes.
