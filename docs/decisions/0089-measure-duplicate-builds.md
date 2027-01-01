# 0089 · Measure two fresh builds

> **Current cross-reference.** For I11, use the [artifact comparison](0088-compiled-restored-equivalence.md) to check the outputs alongside these workload observations.

Equal workload identities can describe incomplete observations. Even two
apparently successful runs that contain only `suite` and `r0.cold` omit
the other replay, control and compiler checks. An enabled object cache
also says nothing about whether either build compiled its inputs.

The [comparison](../../tools/duplicate_builds.py) reads two raw
[I1 samples](0013-replay-measurements.md) from the same reviewed checkout.
It uses the installed [benchmark harness](../../tools/benchmark.py) to
derive workload and toolchain pins, check the ordered measurements and
their typed details across runs, and validate both complete runs. This
keeps the [within-run checks](0042-measurement-scope.md) in one place.
The workload is checked again after validation. Keep the checkout stable
throughout, since endpoint checks cannot detect a change that was undone.

One enclosing run can use multiple internal workers. Require a fresh
workspace, one enclosing run at a time and exact agreement on all
recorded host and scheduler fields. A harness that declares diagnostic
workers must report fresh compilation. Reuse of prior diagnostic objects
excludes a sample from this comparison. Normal reuse of the installed
toolchain and verified compiler archive is part of the I1 procedure.

The [reproduction guide](../duplicate-build-measurements.md) describes
the input bounds and signed changes. The [regressions](../../tests/test_duplicate_builds.py)
include the original two-phase false success, stale pins, different work,
restored objects, inconsistent timing, and malformed or duplicated input.
A digest identifies the supplied observation. It cannot authenticate the
host or establish that a second build happened. Keep artifact comparison,
cold replay, [budgets](0061-joint-budget.md) and
[qualification](../qualification.md) separate.
