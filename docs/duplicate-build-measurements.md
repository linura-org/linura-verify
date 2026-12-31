# Duplicate-build measurements

Pair two completed benchmark samples from fresh single-worker runs:

    python3 -I -B tools/duplicate_builds.py first.json second.json

The command checks that both samples use the same environment, phase inventory and phase scope. It reports per-phase CPU and wall deltas and peak RSS delta. It rejects changed inputs, changed phase scope, failed or timed-out phases and invalid resources.

Keep the two raw samples, exact revisions, toolchain pins, commands and output roots. This comparison does not establish independent replay, artifact equivalence, a speedup, a release budget or qualification. Use the compiled/restored artifact comparison and cold replay separately.
