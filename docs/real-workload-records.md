# Real workload measurement records

Create a fresh benchmark sample on the reviewed checkout, then validate it against the same checkout and pinned inputs.

    python3 -I -B tools/real_workload.py sample.json .

The command emits one canonical real-workload line. It requires the suite, r0.cold and one q14.* phase, and rejects any failed, missing, repeated or malformed phase. It binds the source inventory under contracts, lean, crates, profiles and tools to a SHA-256 fingerprint and reports per-phase CPU and wall observations plus peak process RSS.

These are observations of one completed run. They are not independent replay proof, a worst-case bound, a performance claim or qualification evidence. Keep the raw benchmark sample, exact checkout revision, toolchain pins, host context and command together. Re-run after any source, checker, compiler, dependency or workload change. A changed fingerprint invalidates comparison with the old record.
