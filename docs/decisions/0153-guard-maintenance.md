# 0153 · Select replay work across guard repairs

## Decision

[H3](0125-guard-repair.md) checks each candidate in a fixed family.
The checked model packet and code 1 can both remain unchanged when a
local binder changes. A repair cache keyed only by that packet and code
would reuse the old source mapping. In the [H4 experiment](../../tools/h4.py)
a consistent rename of both occurrences of `room` to `left` must instead
invalidate that mapping and fail composition against the original R0 unit.

After H1 and H3 have removed their producers, run the consumer-local
[Q14 selector](../../tools/incremental.py) over two mandatory roots.
The model root imports the fixed checker policy and full M0 packet.
The repair root imports that root, the exact Rust bytes and the canonical
proposal. Keep the model dependency throughout, including the two
counterexample steps. It represents the fixed caller context.
Only the model process checks the full packet against every M0 obligation.
The [guard consumer](../../lean/H3Replay.lean) checks the source-specific
witness on each fault. On success it composes the credit proof and audits
the projected caller guarantee. Compare each selected result with a fresh
pass over both roots, including reasons, inputs, subjects and axioms.
Neither pass can publish evidence.

## Exercise recovery

| Change | Expected work |
| --- | --- |
| Overflow, underflow, repaired guard | Both roots initially, then the repair alone for each edit. Preserve the two different fault observations. |
| Unchanged candidate | Only the full comparison runs. |
| Replace the original proof with the H1 scripted proof | Recheck both roots despite the identical Rust text. |
| Rename the binding, preserving the hint | Recheck the repair. Require the precise kernel rejection on both paths with empty outputs. |
| Restore the binding | Start fresh after rejection. |
| Revoke the common policy | Deny both roots by reverse propagation and an independent forward traversal. Run no kernels. |
| Reinstate trust and then lose the selector index | Rebuild both roots on each step. |
| Restore the original packet, interrupt and restart | Deliberately stop after a successful model check. Discard the generation and rebuild both roots. |

For the eleven completed transitions the [Impact proof](0134-replay-premises.md)
checks both reachability and the graph domain. Toggle each root once per
transition and require all 22 incorrect selections to fail. The interrupted
transition has no completion claim. Retain the original Q14 controls and
H3 Rust differential unchanged.

## Measure and bound the claim

Run `python3 -IB tests/test_h4.py` for protocol controls and `make check`
for isolated replay. The maintenance kernel calls share a separate
120-second deadline. Worker errors, timeouts, disagreement, changed inputs
and unexpected output abort the experiment. Keep the existing process
limits and the separate bounded Impact run. The I1 `h4.maintenance`
phase includes the full comparisons and controls. It records packet,
source and hint digests, work and impact claims. Reconcile the original
packet with H3 and cold replay and the replacement with H1 offline
replay. Distinct digests keep the ordering of the tagged proof facts
stable when reconstructing the measurement. The live selector also
compares the complete packet bytes.

The Q05, Q07, Q12 and Q14 controls exercise invalidation and recovery
within one process. Python input extraction, process isolation, the
pinned compiler and host remain trusted. This experiment provides no
persistent reuse, release qualification, S3 completion, inference
measurement or speedup claim. Broader maintenance requires a checked
binding from each supported repair language to its caller contract.
