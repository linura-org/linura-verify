# 0125 · Repair an overflowing guard under the original caller contract

[H3](../../ROADMAP.md#ai-assisted-development) extends the [H2 search](0059-loop-repair.md)
from certificate changes to a bounded Rust edit. Keep the existing
[credit function](../../crates/arithmetic-fixtures/src/credit.rs) and
its [R0 caller guarantee](../../lean/SourceClaims.lean) unchanged. Use
disposable candidates. A proposed change to the input domain requires
separate specification review.

## Restrict the proposal

The [worker](../../lean/H3Export.lean) proposes a guard offset encoded by
the canonical JSON array `[code,0,255]` with a trailing newline. The last
two entries must preserve every byte. Only the consumer chooses the R0
term, source spelling, observations and expected formula. The worker
cannot submit source, proofs, test results or assumptions. The
[driver](../../tools/h3.py) parses each resulting file and checks the
binding and changed guard against the model before replay.

| Code | Limit | Checked observation |
| --- | --- | --- |
| 2 | `room + 1u8` | On `(0,0)` the limit overflows. Preserve this failure on the original bad guard. |
| 0 | `room - 1u8` | On `(255,0)` the limit underflows. This failure belongs to the second candidate only. |
| 1 | `room` | Return the saturated sum for all 65,536 pairs, including both failed inputs. |

After each failure, the worker eliminates offsets that put the limit
outside the byte range at any supplied endpoint. The
[witnesses](../../lean/H3.lean) require exact rendering, lowering, a
specific source execution and a model safety refutation. Only checked
failures supply feedback. Narrowing to `[2,1,255]` to exclude the first
failure must be rejected before the consumer writes a result.

## Check the repaired program

The [consumer](../../lean/H3Replay.lean) composes the original M0 credit
proof with the exact repaired text through the existing
[source bridge](../../lean/SourceBridge.lean). It checks the external
saturated-sum guarantee, rejects reattaching the original witness, and
audits transitive axioms throughout. The proposal workspace is retired
before another restricted process checks the repair. All attempts
and the confirmation share the H1 deadline and proposal budget.
Unknown responses, timeouts, missing output and disagreement fail the
campaign. Historical counterexamples remain bound to their source digests.

Run `python3 -I -B tests/test_h3.py` for protocol controls and `make check`
for the complete campaign. The [Rust differential](../../tools/h3.rs)
requires both exact inputs to panic on the respective bad programs and
checks the entire repaired byte square against saturating addition with
overflow checks at optimization levels 0 and 3. Rust execution is a
cross-check under the existing compiler and host assumptions. It
cannot discharge the source proof. The diagnostic phase `h3.guard`
records attempts, inputs, source digests, checker, producer, model
packet and offline result. Measurement validation binds that packet to
cold replay.

This known three-expression family provides no evidence of open-ended
repair, performance improvement, qualification, or arbitrary Rust support.
The public R0 registry and admission authority stay unchanged.
