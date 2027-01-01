# 0149 · Isolate Rust meter inputs during parallel verification

## Failure

The [group 7 jobs](../offline-schedule.md) for [E1 frames](0038-meter-traces.md),
[E1 streams](0050-meter-stream.md) and [E3 monitoring](0062-meter-monitor.md)
use separate compiler directories. They previously staged their Rust
profiles into the same shared source tree. Every worker copied
`profiles/meter/device.rs` to the same destination before reading it.

In [the failed proposed-merge check](https://github.com/linura-org/linura-verify/actions/runs/53129313300/job/164521945319)
the stream saw the full device. The frame job failed its reset control.
Opening the monitor's destination for writing and pausing before the copy
reproduced the exact frame program and device identities on the parent.
The frame reader saw zero bytes. Restoring the device afterward cannot
repair that observation.

## Decision

[The shared adapter](../../tools/meter.py) reads each job's reviewed
profile into memory. Read credit and remaining from the coordinator's
existing staged arithmetic. Compare both helpers to the checkout.
Reject redirected, empty, missing, oversized or colliding inputs. The
existing diagnostic packet bound applies to each Rust source.

Only the job's fresh compiler directory receives the dependencies, corpus,
driver and original or mutated module. Check their exact bytes and
reconcile the whole input with the checkout and staged helpers after each
comparison. Keep the existing logical identity keys and the shared-device
measurement check. The three jobs remain independently schedulable.

## Reproduction and limits

Run `python3 -IB -m unittest discover -s tests -p 'test_meter*.py'`.
The [isolation tests](../../tests/test_meter.py) hold the previous shared
path open with empty and partial content while all three readers run.
Require unchanged shared bytes, full independent program identities and
one device identity. A genuine changed input must still fail.

Run `make check` with `LINURA_VERIFY_JOBS=1` and again with
`LINURA_VERIFY_JOBS=3` on a capable host. Compare the `e1.rust`,
`e1.stream` and `e3.rust` phase details. Require both optimization levels
and the reset, discarded-tag and stale-clock controls. Durations may
differ. Scheduling limits can reduce actual concurrency. No cached
result, retry or new dependency is involved.

This addresses a shared writer in I10. The jobs still trust the checkout,
compiler and host. Process separation provides no hostile-code isolation.
Independent proof replay, qualification and admission remain unchanged.
