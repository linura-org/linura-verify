# 0086 - Bind real replay workload records

The existing I1 sample is a diagnostic measurement, not an admission result. A real-workload record makes the measurement boundary explicit without treating a phase name or a copied workload ID as independent evidence.

The record is produced from one completed benchmark sample and a separate repository root. It requires the suite, a cold R0 replay, and at least one selective Q14 replay. It fingerprints the actual contract, Lean, crate, profile and tooling files, retains each phase's CPU and wall observations and scope details, and records the sample's peak process RSS. The summary also reports the aggregate observed phase costs and input count.

The tool rejects failed, missing, duplicate or malformed phases, redirected inputs, oversized files and incomplete source inventories. Changing a source changes the fingerprint; it does not silently reuse the previous measurement. The record is diagnostic only: it does not prove replay independence, establish a speedup, define a release budget or confer qualification. Independent replay and qualification remain separate gates.
