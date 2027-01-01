# 0107 · Bound source inventory separately from proof facts

> **Current cross-reference.** I13 groups imports for the [incremental compilation comparison](0092-incremental-invalidation.md). Q14 retains its existing bound on proof facts.

## Problem

The [repository compilation experiment](0092-incremental-invalidation.md)
used the Q14 limit of 256 facts to reject large Python inventories *before*
grouping cyclic imports. On revision `79ccc786ec53597e39ce624685dfd853675e3b0c`
there were 248 Python files and only 134 components. One component had 114
members. Adding nine independent modules would force a full comparison
despite sufficient room in the selector. The previous all-pairs reachability
table could also retain a quadratic number of entries.

## Decision

Move the [import component builder](../../tools/import_components.py)
out of the source proof consumer. Bind its bytes in the compilation
driver's runtime and both revision contexts. The [Q14 selector](../../tools/incremental.py)
continues to require an acyclic graph of at most 256 facts and 64
premises per fact. Its byte identity changes. Invalidate previous checker
evidence under the [migration policy](0010-local-trust.md#migration-and-evaluation).
The scanner supplies no new premise in a proof.

The historical implementation model also binds the selector file.
Regenerate the demonstration pins for [I5](0023-historical-implementations.md)
and [I6](0029-implementation-conformance.md) after reviewing that change.
Compare both revisions of both fixtures. Each descriptor changes its
model field and each matrix changes its subject references. The stored
Rust sources and stack images, ordered goals, signatures, assumptions,
exclusions and contracts must remain identical. Keep the counterexample
at input 10 with observed value 11. Never repin external evidence
automatically.

Allow at most 1,024 Python files and 64 direct imports per file for
component discovery. Use iterative depth-first searches to compute
finishing order and traverse the transpose in decreasing finishing order.
This keeps the graph walks linear in files plus edges and avoids Python
recursion limits. Sort the members and the external component names for
stable fact construction. Retain the smallest path as the component name,
each member's mode and source binding, and the original ordered imports
including repeated and internal edges. Preserve every distinct external
component dependency. An edit within a cycle invalidates the entire
component and its callers. Compare both generations' reverse edges when
components split, merge or disappear.

Retain the complete independent compile in a fresh worker on every run.
It follows raw imports forward without relying on the component map or
saved artifacts. All worker, Git, runtime, quarantine and disagreement
checks remain in force. No test, proof or qualification step may be
omitted on the strength of the report.

## Reproduce

Run the [CLI](0092-incremental-invalidation.md#run-locally) with the
revision above as both arguments. Check that the selected list is empty
on the second pass and the clean list still has all 248 files. The
diagnostic fields `components` and `largest_component` describe the
target, independent of how much could be reused. A global edit can
require every file even if the graph fits.

When `fallback` is true these counts are unknown. Inspect `fallback_reason`
for unresolved imports, unsupported layouts, a source or component count
limit, a source or component import limit, or a rejected graph. Retain
no index after this complete comparison. An unavailable compiler, bad
output or failed integrity check still stops the experiment.

Run `python3 -I -B -m unittest discover -s tests -p test_import_components.py`.
The [controls](../../tests/test_import_components.py) check all 512
directed three-file graphs against a separate reachability algorithm.
A 259-file trial uses real compiler workers across an edit, cycle split
and repair. Only three files need selective compilation in each change.
The clean path still compiles every source. These diagnostics make no
claim about runtime imports or end-to-end CI speed.
