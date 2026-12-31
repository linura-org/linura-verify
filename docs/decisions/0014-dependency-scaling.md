# 0014 · Measure dependency scaling

How much work can a single edit invalidate? [Q14](../../ROADMAP.md#selective-replay) checks real proof terms for three roots. [I2](../../tools/scaling.py) exercises the same [selector](../../tools/incremental.py) on larger graphs. Every fact is a mandatory root so the number of affected facts is directly observable.

## Workloads

The three largest trees each have 256 facts and 255 edges. Changing the root forces the same amount of replay at very different depths. On the binary tree, changing one internal node or 64 leaves forces the same amount of replay at very different edit sizes.

| Case | Shape | Changed facts | Expected rechecks |
| --- | --- | --- | --- |
| `small`, `medium`, `chain` | Chains of 8, 64 and 256 facts | First | 8, 64, 256 |
| `binary`, `star` | Binary tree and star of depth 8 and 1 | Root | 256 each |
| `subtree` | Binary tree | Node 3 in breadth-first order, starting at 0 | 64 |
| `unchanged`, `leaf` | Binary tree | None or the last leaf | 0, 1 |
| `quarter`, `half`, `all` | Binary tree | Last 64, 128 or 256 nodes | 64, 128, 256 |
| `dense` | Each node imports up to 64 immediate predecessors in sequence, giving 14,304 edges | Node 128 | 128 |

The dense graph reaches the maximum edge count for 256 facts with distinct earlier premises. Three controls close the longest chain into a cycle, add a 257th fact or attach 65 premises to the last node. Each must fail for the expected reason before evaluation starts.

## Reproduce and interpret

Use the [offline benchmark procedure](0013-replay-measurements.md#reproduce-a-run). Inspect the `i2.` phases in each `I1 sample`. For the Python regressions alone, run `python3 -I -B -m unittest discover -s tests -p test_scaling.py` on Linux.

Each case starts a fresh trial. A full baseline seeds one generation. A node result hashes its identifier, local byte and ordered roles, premise identifiers and results. The selective pass and a clean pass must agree on every row and on the complete observation. Comparing the two full generations identifies which rows changed without using the reverse index. Both the callback arguments and the reported sets must match the expected work exactly.

The enclosing phase records fact and edge counts, longest path in edges, maximum direct fan-in and fan-out, number of edits and the two observation digests. It times selection, both callbacks and comparison. Graph construction, seeding and the final work checks count only toward the suite. The nested phases include rebuilding the complete observation even for zero selected facts.

The callbacks measure hashing and reconstruction. They never check a proof or issue a decision. Fewer selected nodes need not make a run faster. Keep real Q14 results separate, compare like workloads and leave [release budgets](../qualification.md#4-reliability-and-performance) to controlled measurements.

For a paired kernel measurement on a real Rust crate, see the [A4 call graph experiment](0035-call-graph-replay.md). It reports the cost of invalidation, full fallback and repair separately from the I2 hash workloads.

[Matched controls](0096-paired-graph.md) repeat the I2 callbacks on the same fact names and ordered edges as the A4 crate. Compare affected fact rows with checked exports for each source edit.
