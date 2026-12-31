# 0059 · Repair a loop invariant and rank after a provider change

[H2](../../ROADMAP.md#ai-assisted-development) asks whether a scripted worker can recover a proof for a changed provider under the same caller contract. Use [A7](0037-terminating-loops.md) because its finite byte domain lets the kernel check a proposed invariant and rank without trusting a search procedure. This measures a deterministic example of repair. It gives no estimate of productivity, discovery on unseen programs or inference cost.

## Freeze the caller

The [model](../../lean/H2.lean) admits multiples of six from 0 through 240. A helper repeatedly adds a constant while its byte is below 240. For every admitted input and every budget of at least 240 updates, both the source and the lowered guard and body must return exactly 240. The old helper adds six. A separate request selects the revised helper, which adds two. Each request fixes the provider independently of the submitted bytes.

Search can suggest only two positive byte values in a canonical JSON array followed by one newline. With hint `[s,d]`, require the state to be at most 240 and divisible by `s`. Rank the state by the whole part of the remaining distance divided by `d`, capped at 240. The cap gives a direct bound for the caller even before proving descent. It leaves every value in this template unchanged. The packet has no place for new assumptions, goal text, code or a verdict.

## Discover a repair

The restricted [script](../../lean/H2Export.lean) receives the prior hint. On retry it also receives a failed transition. If the successor is outside the congruence class, take the greatest common divisor of the stride and successor. If the rank failed to decrease, take the greatest common divisor of its denominator and the increment. These are heuristics. Neither operation guarantees a certificate for another loop.

| Request | Hint | Required observation |
| --- | --- | --- |
| Original | `[6,6]` | The invariant, termination argument, lowering and caller goal check. |
| Revised | `[6,6]` | 0 advances to 2, outside the invariant. |
| Revised | `[2,6]` | 2 advances to 4. Both have rank 39. |
| Revised | `[2,2]` | The invariant includes the new intermediate states and the rank decreases. The full caller goal checks again. |
| Revised control | `[1,1]` | The weaker invariant includes 239, which advances past 240. This is a bad certificate even though that state is unreachable from the admitted inputs. |

The [consumer](../../lean/H2Replay.lean) scans the byte states to choose a proof to construct. It uses the existing kernel and transitive axiom check for either result. A failure proves a failed obligation at a particular state and the falsity of the A7 verification test for this hint. The failure does not refute the caller. Success requires kernel reduction of the entire A7 test, an A7 certificate for the exact proposed rule, and a proof of the caller goal independent of that rule. The [driver](../../tools/h2.py) separately checks the witness and diagnosis with the Python A7 oracle. Any disagreement stops the experiment.

## Reproduce

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). The `h2.original` and `h2.controls` phases run separately before search. Controls also reject extra fields, a zero parameter and noncanonical bytes. The `h2.repair` phase includes `h2.offline`, which removes the producer and starts a fresh consumer process on the successful bytes. Do not sum those nested durations. Run `make design` for the [driver regressions](../../tests/test_h2.py) without Lean.

One [H1](0032-frozen-goals.md) budget covers invariant and rank repair together, including producer removal and offline confirmation. Allow three serial proposals, three fresh checks and one final replay within 120 seconds. Reserve up to 1 MiB per proposal from 2 MiB total. The H2 syntax further limits an actual hint to ten bytes. Record attempt parents, bytes, digests, reasons and transitions. Resource exhaustion, late success, malformed output, unexpected failures and missing confirmation all leave the experiment unfinished. Process limits and isolation remain mandatory.

The consumer trusts the reviewed model, source snapshot, toolchain, kernel, host and restrictions. Only `propext` is permitted in the checked theorems. Changes to the isolation entry list affect checker identity. No external model, third-party callback, general Rust loop extraction, public packet format or release approval is introduced.
