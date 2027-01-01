# 0062 · Check meter delivery conditions at use

> **Current cross-reference.** [E3](../../ROADMAP.md#identifier-inventory) checks the observations at the point of use. The [E1 trace](0038-meter-traces.md) specifies how an admitted frame affects the meter.

## Decision

Place an experimental monitor at the [E1 complete-frame boundary](0038-meter-traces.md). A trusted environment supplies a single observation for each attempt. Time is an abstract natural number. The monitor begins closed with generation and tick zero. It records the largest generation and tick seen, including failed attempts.

Each attempt must carry a current grant and an available reply path. Its tick must be at least the last recorded tick. Two operations complete the rule.

| Attempt | Further checks | Effect on admission |
| --- | --- | --- |
| Restart | Strictly newer generation and tick below the supplied exclusive deadline | Send the actual reset frame `(0, 0)`, report its reply, install the deadline and expect sequence zero. |
| Send | Same generation, exact next sequence and tick below the installed deadline | Deliver one frame and advance the sequence. A malformed command still consumes a slot and returns the E1 error. An ordinary reset command cannot renew the grant. |

A failed check delivers no frame. It closes the gate, discards the old sequence and deadline and records a withheld position in the history. Resubmitting with healthy observations cannot reopen it. A fresh restart must exceed **every** observed generation. Even a failed restart consumes its generation. This conservative rule allows denial of service through spuriously high readings. There is no availability guarantee.

The shortest expiry regression starts generation 1 at tick 2 with deadline 4. A credit of 7 arrives at tick 4 with sequence zero and both flags true. The observation trace is a successful zero followed by a withheld position. A monitor testing the previous tick reports a successful seven instead.

## Evidence

[MeterMonitor](../../lean/MeterMonitor.lean) treats every finite list of attempts, without a bound on the number of generations, frames or ticks.

- `exactCheck` connects the executable Boolean to the validity predicate. `scheduling` checks the schedule against the separate `Follows` relation, including slot advancement, high water marks, reset and withdrawal.
- `mustRestart` rules out a send from a withdrawn state. A subsequent permitted attempt must increase the generation, respect the retained time, fit within its new lease and issue reset.
- `align` lifts an arbitrary successful E1 trace through the withheld positions. `compose` accepts any implementation satisfying the E1 contract. The complete mask of replies agrees with the schedule and removing withheld positions leaves exactly the E1 specification on the delivered frames. A withheld position is distinct from a device error.

[Restricted replay](../../lean/MeterMonitorReplay.lean) checks the entire M0 packet again, composes its two arithmetic proofs through the E1 contract and checks `Replay.monitor`. The same proof must fail at the kernel when the rule reuses the previous tick. `Replay.stale` refutes that rule on the two-attempt regression. Both roots retain the existing axiom allowance.

Run `make design` for [regressions](../../tests/test_meter_monitor.py) and `make check` for the pinned proof and [differential checks](../../tools/meter_monitor.py). The [Rust monitor](../../profiles/meter/monitor.rs) uses byte inputs and a wider next slot. After sequence 255, slot 256 cannot be sent as a byte. A newer generation can reset it. At generation 255 no further restart is representable. Neither counter wraps.

The test driver checks 2,750 histories with 11,253 attempts including every length-three suffix over fourteen representative events after a valid restart. Python projects the frames, calls the existing E1 simulator and reinserts withdrawals. The [driver](../../profiles/meter/attempts.rs) compares every reply and gate state at optimization levels 0 and 3, including the previous-tick mutation against its own oracle. The `e3.monitor` and `e3.rust` measurements link to the E1 packet and Rust device respectively. Differential evidence covers only this corpus.

## Remaining assumptions

The environment must supply authentic observations bound to the exact attempted command, generation and sequence. One atomic transition spans sampling, state update and delivery of the reply. A missing grant or unavailable reply path must be represented by a false flag. The monitor cannot detect a forged sample, a clock that stops advancing, an unreported revocation, or a lost reply after sampling. A lease alone cannot establish physical time or guarantee uninterrupted execution.

The theorem concerns a single monitor history. Persistence across power loss, generation allocation across boots, serial transport, resource adequacy, platform enforcement and independent deployment replay remain open. The [stream receiver](0050-meter-stream.md) handles chunking separately. The transport must prevent a pending tag from an earlier generation from supplying part of a new frame. There is no new source correspondence, firmware or deployment claim. Public replay rules stay unchanged. Changes to the checker inputs require the existing [policy migration](0010-local-trust.md#migration-and-evaluation).
