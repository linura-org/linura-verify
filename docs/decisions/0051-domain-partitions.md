# 0051 · Compose checked intervals for a unary byte contract

[I6](0029-implementation-conformance.md) checks up to 32 tuples per root. Counting eight successful checks cannot establish that they covered a whole byte domain. The checks might overlap, miss an endpoint or describe different functions. I7 makes each interval and the composition part of a single proof for one normalized A5 entry and its exact F3 image.

## Domain and budget

The [consumer](../../tools/i7.py) chooses a source tree, F3 artifact and one to four range contracts. Each selected entry has one `u8` argument and a `u8` result. Input and output bands are closed, nonempty byte intervals. The input may start above zero. Partition it into at most sixteen nonempty intervals of at most 32 points each. Unequal widths and singleton intervals are allowed.

In each goal, the first interval starts at the input minimum. Each subsequent interval starts at the preceding maximum plus one. The last maximum must equal the requested upper bound. Endpoints use natural numbers, so advancing past 255 yields 256. Validate the entire layout before searching. A batch spans at most 1,024 input positions across all goals. Existing worker limits also apply to proof checking. A timeout withholds results.

## What the proof establishes

The [proof](../../lean/I7.lean) counts matching intervals for each natural number. `coverage` proves that every requested input occurs exactly once and every other input occurs zero times. `compose` transfers the local I6 claims to the full input domain. On success every admitted input terminates with an in-range result and empty trace. On failure it lifts the first reported local witness to a counterexample for the full band. A faulty frame cannot count as a counterexample.

The [isolated worker](../../lean/I7Replay.lean) searches for violations, then supplies literal intervals and proposed witnesses to the kernel. All local checks must hold even when an early interval already fails. `I7.certify` requires the checked table, unary signature, selected entry index, exact image equality, complete layout and every I6 check. It constructs an I6 stack proof per interval and composes the claims for both source and target. The key binds the consumer checker, extracted plan including source references, F3 bytes, entry, contract and partition order. No archived verdict or externally supplied proof closes a goal.

## Reproduce and inspect

Run `make check` and inspect the `I7 partitions` report. The offline exercise shares the I6 build directory and starts fresh restricted workers. Each goal covers 0 through 255 in eight intervals of 32 points.

| Entry | Required result | Expected finding |
| --- | --- | --- |
| `limit` returns the input up to 32 and zero above it | 0…32 | Proved |
| Same `limit` | 0…31 | At 32 the result is 32, the first point in the second interval |
| `dec` subtracts one | 0…255 | Underflow at 0 |
| `inc` adds one | 0…255 | Overflow at 255 |

The `i7.controls` phase substitutes a different operation in the expected table and then in the F3 image. Both rejections must leave empty outputs. During `i7.replay`, changing the scope key, dropping or repeating intervals, inventing a fault or erasing an actual violation must fail kernel checking. [Lean tests](../../lean/I7Tests.lean) cover internal gaps, overlap and incorrect results. [Consumer tests](../../tests/test_i7.py) exercise inventory order, scope drift, inconsistent reports and workload limits. Measurements must agree on the checker, subject, image, request and counts.

## Boundaries

This is an offline experiment under the existing pure scalar interpretation. I6 historical comparison and its 32-tuple limit remain unchanged. I7 supports unary bytes only. Wider integers, multiple inputs and cross-revision aggregation remain outside the experiment. Source extraction, goal construction, worker and host remain trusted under the same kernel axiom policy. This adds no Rust correspondence, native execution or release qualification claim.
