# 0032 · Replay scripted attempts against frozen M0 goals

Experimental [H1](../../ROADMAP.md#ai-assisted-development) baseline. The hypothesis is that two constructions of the same three proofs produce different packets and identical findings under the original [M0 policy](0005-model-replay.md). A changed goal, forbidden premise, lost refutation or acceptance without producing checked bytes falsifies this experiment.

## Inputs and proof boundary

Run `make check` with the pinned tools. The [driver](../../tools/h1.py) fixes the policy from the staged checker and model files and the ordered roots from the consumer. It sends the same immutable request, attempt number, parent and remaining byte allowance to each local worker adapter. Only reviewed adapters run in Python. Never import an external producer as a callback. Actual production runs under [isolation](../../tools/isolate.py) in a different directory with one writable packet.

The [authored exporter](../../lean/ProofExport.lean) inlines the original theorems. The [script](../../lean/H1Export.lean) assembles the five fields of each positive claim from the separate domain and correctness proofs, totality, safety and purity. Both use the same human lemmas and preserve the bad guard refutation. This tests assembly and repair of proof terms. It cannot measure independent discovery or human authoring effort.

The original [consumer](../../lean/CheckPacket.lean) reconstructs the goals from local definitions. For every candidate a fresh restricted process checks the exact term packet in order. Only the original transitive axiom allowance applies. The driver requires byte equality, the complete inventory and normal quarantine checks. No proof from a rejected attempt carries over. After deleting the producer directory, replay the successful scripted packet again. Public replay has no dependency on either worker.

## Expected observations

| I1 phase | Inputs and expected result |
| --- | --- |
| `h1.authored` | One checked attempt, byte-identical to the ordinary M0 packet. |
| `h1.scripted` | The other theorem fails against the credit goal. A well-typed unused local depending on `Classical.choice` fails the axiom audit. The assembled packet then checks all three roots. |
| `h1.offline` | The same scripted packet and checker reproduce both positive claims and the refutation with the producer removed. |

Inspect the raw I1 sample for packet digests, bytes, parent numbers and rejection categories. Phase wall and CPU time include retries and checks. Common module compilation is outside the two attempt phases. For repeated runs use [the benchmark protocol](0013-replay-measurements.md). Strategy order is prescribed, including both negative controls. These timings do not estimate search productivity.

Each chain has at most three serial attempts, a shared 120 second deadline and a 2 MiB packet budget. Reserve a full 1 MiB output before each attempt. The [process limits](../../tools/isolate.py) apply separately to each exporter and checker. At most six such processes run per chain. Setup and the independent final replay are separate. A timeout, exhaustion, unreadable packet, unexpected exit, stale output or contradictory inventory cannot complete the experiment. Only the two designated checker rejections permit retry. The [driver tests](../../tests/test_h1.py) exercise those boundaries independently of Lean.

## Remaining assumptions

The host, restrictions, checker implementation, compiler, kernel and library remain shared. The benchmark and diagnostics are outside admission. No optional model, remote execution, release permission or new axiom is introduced. H2 still needs search on unseen changes and a separate accounting of inference costs.
