# Comparing selective and clean replay concurrently

I10 schedules the two paths. [Q14](../ROADMAP.md#selective-replay) still requires complete agreement, including the negative controls.

The [Q14 experiment](../ROADMAP.md#selective-replay) makes one change at a time.
Each successful change needs two observations of the same request. The clean
traversal can start when the [selector](../tools/incremental.py) invokes its
first eligible callback. It needs no result from selective replay.

## Schedule and isolation

* Use at most two concurrent traversals, after the independent diagnostic
  builds finish. Use the [native scheduler](offline-schedule.md) slot count,
  including CPU affinity and visible CPU and memory ceilings. One slot or
  an existing multiprocessing worker keeps the traversals serial.
* The coordinator owns the dependency index, previous generation and
  selective callback. The [driver](../tools/q14.py) spawns one fresh Python
  process for the clean traversal. That process receives the common inputs
  and starts with all mandatory roots and an empty collection of prior rows.
* Both paths copy the explicit consumer inputs into separate temporary
  directories. They check the original packet bytes, model policy and source
  identity before replay. Selection and output files stay local to each
  traversal. Each kernel invocation still uses the [restricted
  worker](../tools/isolate.py) and the original packet, inventory, axiom and
  quarantine checks. The compiled consumer modules come from the current run.
* Collect the full result only for the selector's second callback, which
  must request all roots and supply no earlier rows. Compare the complete
  observations and actual work as before. Join the worker before changing
  any contract or proceeding to the next step.

Revocation and restoration under denial never start either traversal. The
interruption control stops after the first M0 check. Both checks of the
deliberately false clause stay serial and must refuse the same obligation.
A worker error propagates and leaves no index for reuse. Disagreement keeps
the two traces and disables reuse in that trial.

## Reproduce

Run the focused [driver tests](../tests/test_q14_parallel.py) without Lean.

```sh
python3 -I -B -m unittest discover -s tests -p 'test_q14*.py'
```

With the [pinned tools](../CONTRIBUTING.md#local-checks), use the same
revision and host with at least two available CPUs. Run each mode separately.

```sh
LINURA_VERIFY_JOBS=1 make benchmark
LINURA_VERIFY_JOBS=2 make benchmark
```

Compare all fourteen `Q14` messages, including each observation digest, the
rechecked and reused roots, refusals and interruption. Keep raw samples.
In the [I1 measurements](decisions/0013-replay-measurements.md), the ten
successful pairs retain `.selective` followed by `.full` regardless of
completion order. Each process measures its own callback and waited-for
kernel CPU time. The enclosing phase records the worker limit, actual
calls and elapsed time through comparison and cleanup. Use its wall time
for each change. Adding the two nested durations double counts overlap.
Compare the [two dependency-depth witnesses](decisions/0164-replay-depth.md) through each completed trial's impact digest. Keep all three verdicts and confirm the same depth-control scope in both modes. Keep serial and parallel samples separate and report host contention.

These timings establish no release budget or new proof. The public R0
consumer still requests both entries and cannot load a Q14 result. As
with other driver changes, checker identity includes the updated native
driver. Reconstruct the current plans and follow the existing
[policy migration procedure](decisions/0010-local-trust.md) for older evidence.
