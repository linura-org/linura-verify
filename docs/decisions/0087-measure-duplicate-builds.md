# 0087 - Measure duplicate fresh builds without overclaiming

A second successful benchmark run is useful only as a measured comparison on the same declared scope. Matching workload IDs or equal JSON objects do not establish independent replay or artifact equivalence.

This tool accepts two completed I1 samples, requires a fresh single-worker environment, checks the complete phase order and each phase's scope details, and reports per-phase CPU and wall deltas plus peak RSS delta. It rejects environment drift, changed phase scope, incomplete or timed-out phases and invalid resources. The two samples remain separate inputs and the output explicitly carries false independence and qualification claims.

Use this record together with the materialized artifact comparison, exact source and toolchain pins, and cold replay. It is an observation of two runs, not a speedup, reproducibility proof, release budget or qualification result.
