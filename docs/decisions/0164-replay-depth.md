# 0164 · Check exact dependency depth in each replay generation

## Decision

Extend [J18 premise checks](0134-replay-premises.md) with a certificate
for each generation's directed import graph. The Python graph builder
already rejects cycles. Previously the independent checker could accept
both selection and domain for an unchanged self-import. No seed reaches
that declaration, every referenced key exists and the mandatory root is
unselected. Acyclicity therefore depended on the Python construction step.

Preserve that step, the [Q14 impact proof](0108-selective-impact-proof.md)
and every independent replay. The [adapter](../../tools/impact.py)
proposes one number per declaration in strict key order, using the
existing dependency traversal. The [Lean consumer](../../lean/Impact.lean)
checks both tables independently, including declarations outside the
selected set. The edit relation still uses both generations. Combining
their imports for cycle detection would reject a legitimate reversal of
an edge between revisions.

## Statement

Leaves have depth zero. Every import must strictly decrease depth and
every positive depth must be witnessed by a premise exactly one level
below. Require ordered coverage of the original key list and a depth
strictly below the number of declarations. This rules out gaps, duplicate
or reordered entries, inflated depths and unjustified shallow bounds.

The path relation records the declaration, role and premise at each
step. Induction bounds every path by the depth of its starting declaration.
In particular, a path returning to its start has length zero. Conversely,
follow predecessor witnesses in a well-formed table to obtain a path
with exactly the proposed length. The certificate gives the longest
dependency path in edges. Many distinct roles can reach the same premise.

For an unselected mandatory root in a certified edit, every declaration
on any current import path from that root has the same depth in both
generations. Transfer paths in either direction using the absence of
a seed at each step. Apply the bound in one generation to a maximum path
in the other. The theorem requires an empty denial list. Revocation by
itself only selects against the current graph.

## Validation

Run `python3 -IB -m unittest discover -s tests -p test_impact.py` and
the [H4 regressions](../../tests/test_h4.py). Run `make check` for the
real [Q14 history](../../tools/q14.py) and [H4 repairs](../../tools/h4.py).
Use the [worker comparison procedure](../q14-parallel-replay.md) for
both execution modes.

Keep the original two verdicts for every case and require a third one
combining them with both depth checks. Preserve the thirteen completed
Q14 trials, interruption, sixteen selection controls, fourteen malformed
domains and two valid boundaries. Add a 256-node chain, a diamond with a
shorter direct edge, and an edit reversing dependencies. Require sixteen
more controls to pass the first two predicates and fail the third,
including a disconnected cycle, prior-only and current-only cycles during
denial, the unchanged self-import and stale depth assignments. The focused
tests compare path lengths across all 1,024 edge subsets for an ordered
five-key graph. All typed proof roots retain the existing transitive
axiom policy.

The `impact.roots` measurement binds the exact witnesses through each
claim digest and binds the extra boundary and control sets. H4 includes
the same depth proposals in each completed repair observation. Recompute
changed checker identities. The internal transport now requires both
witnesses and all three verdicts.

## Limits

Trust remains in dependency extraction, role and byte interning, root
policy, transport and tools. The proof covers the submitted declarations.
It cannot discover a source dependency absent from both tables. Depth
is a graph measure with no claim about elapsed time or stack use. No
public replay, admission, revocation or qualification requirement changes.
