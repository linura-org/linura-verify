# P0 · Check the control flow of every admitted body

> **Current cross-reference.** ADR 0066 applies the [P0 roadmap audit](../../ROADMAP.md#p0--audit-existing-guarantees) to control flow. [A15](../../ROADMAP.md#identifier-inventory) tracks which constructs the extractor can cover.

## Scope

Use the [A4 inventory](0019-rust-extraction.md) through the
[A6 profile](0026-guarded-returns.md). Keep required roots separate from the
whole crate. For example, selecting `linked` reaches `advance` and `clamp`.
The unrelated `tick` and `guarded` bodies still belong to the checked build.
A missing required root is an inventory error under Q02. An unresolved call,
including one in an unselected function, is a separate Q06 unsupported result
with its original byte offset.

Run `python3 -B -m tools.flow_coverage` at the repository root to inspect the
[fixture](../../profiles/a6/lib.rs) for that selection. The data includes the
digest of the entire extraction plan, required roots, reachable bodies, all
body graphs and the modeled loop transfers. This diagnostic grants no authority.

## Edges

Each function has a local entry, normal return and fault exit. Node keys start
with the zero-based statement position. Further indices follow operand positions.
An early return splits the test and value into separate regions. Evaluate operands
left to right. Conditional expressions evaluate only the chosen arm. Checked
addition and subtraction retain fault edges even on paths where a separate
range argument could exclude them. A call names the callee and the caller's
normal and fault continuations. A return inside the callee goes to the matching
call site. For example, `linked` must resume after `advance` at the second
argument of `clamp`. Returning from `linked` there would skip the outer call.

The [driver](../../tools/flow_coverage.py) builds regions from the extracted
syntax and separately reconstructs them from A6 postfix operands, signature
arities and step tags. They share the extraction environment and graph renderer.
Recompute the required graph with the consumer's roots and compare the entire
inventory, including disconnected bodies. Retain the source identity even for a
literal change that preserves all edges.

## Proof and replay

[FlowCoverage](../../lean/FlowCoverage.lean) treats each scalar expression as one
region. For every typed A6 flow and frame, `covers` proves that its traced
transfers form a path through the derived sequence of blocks and end with the
same normal or fault classification as A6 evaluation. In particular a taken
guard can still fault while evaluating its return value. The statement concerns
control transfers. A6 retains its independent result preservation theorem.

For [A7](0037-terminating-loops.md), `loopCovers` proves that a tick faults,
leaves or returns to the loop header and that lowering preserves the transfer.
`redirectedExit` excludes a back edge on a stopping tick. Test all 256 byte
states of drain by seven, fill to 240 and two faulty loops. One faults on
update at 254. The other faults while testing zero. These observations include
states outside some preconditions. A7 certificates carry termination separately.

Run `make check`. Phase `a6.control_flow` reuses the A6 program and the A7
modules from the same run. It audits transitive axioms under the existing
propext allowance, compares typed block sequences and 1,024 tick observations,
and retains both parent identities and the graph digest. Remove a fault edge,
redirect the loop exit, drop a disconnected function, omit a required root,
skip a call continuation and introduce an unresolved call in separate controls.
Run `make design` for the [additional regressions](../../tests/test_flow_coverage.py).

## Limits

The typed proof starts after extraction. The expression-level graph refinement
and call-site mapping rely on the reviewed Python code. A7 loops are typed
models with no general Rust loop extractor. Indirect calls, external crates,
recursion, unwinding, resource ownership, interference and native instructions
remain outside this comparison. An edge indicates a possible transfer. Presence
alone does not establish feasibility, dominance or safety of a resource use.
