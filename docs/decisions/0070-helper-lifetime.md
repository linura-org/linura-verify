# 0070 · Check the original resource at use after a helper returns

> **Current cross-reference.** A11 requires the original loan to remain live at use. The [control-flow check](0066-control-flow.md) alone cannot establish that a helper preserved it.

A caller acquires a loan, calls a helper, then reads through the original handle. The helper can return successfully after releasing that loan. Acquisition still dominates the read. The read fails. Issuing another view over the same byte does not restore the retired handle.

## Caller and interference

The [call model](../../lean/HelperLifetime.lean) checks a nonempty family of alternative routes to a terminal use. Each route can enter through acquisition or bypass it. The call contains a finite ordered schedule of helper effects interleaved with outside effects through resumption. Each effect can release the original resource, add another, or release the designated other resource. The schedule records all relevant actions up to use. It assumes atomic transitions and no other activity during this interval.

| Interference assumption | Permitted outside actions |
| --- | --- |
| `exclusive` | None |
| `stable` | Add or release another resource |
| `shared` | All three actions, including releasing the original resource |

The assumption applies only to outside actors. A helper can still violate the caller's lifetime under any of the three assumptions. A schedule outside the assumption is reported separately. An operation that cannot succeed prevents that route from reaching use. A bypass, unavailable acquisition, excluded schedule or impossible step always withholds a positive result.

`orderExact` checks acquisition on every structural path before use, independently of operation success. `exactRun` relates the executable replay to legal sequences of transitions. `compose` joins sequences at the identical resource state. The local laws require acquisition to establish the resource, every successful transition to maintain or end its lifetime as specified, and the final probe to reflect actual usability. `atUse` transports those laws over any finite execution. `stableCall` proves that a preserving helper tolerates the allowed outside actions under the stable assumption.

`resolved` requires a concrete acquisition, execution and final probe for either a usable or released result. `allSound` proves that a successful family is dominated and every route reaches a successful use. These claims cover the supplied alternatives. An incomplete list of paths cannot establish coverage of a larger program.

## Two contracts

The [resource proofs](../../lean/HelperResources.lean) instantiate those laws independently.

- A [shared view](0044-shared-views.md) acquires a nonempty span. The probe reads index zero of the original loan. The helper can acquire fresh serials and release the first subsequent serial. A released handle stays expired through every permitted history.
- A [FIFO](0046-fifo-histories.md) accepts a distinguished ticket into an empty queue. The caller needs to pop exactly that ticket at use. Later producers can add only a different ticket value. A helper can consume the distinguished head. Appending another item cannot restore it. This contract models the right item remaining at the head, without claiming a reservation mechanism or scheduling guarantee.

The [checked witnesses](../../lean/HelperLifetimeTests.lean) compare an empty helper with a helper releasing the original resource. Both routes enter through acquisition. Lean derives an actual failed read and an actual failed pop. A separate control adds and releases a different resource. This succeeds for a view, while a FIFO cannot remove the second ticket ahead of the first.

## Reproduce the comparison

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Keep the `Helper lifetime` record. The [driver](../../tools/helper_lifetime.py) binds the sources, tools, ordered corpus and expected observations across three measured phases. To inspect one example from the repository root, run the following Python statements.

```python
from tools.helper_lifetime import inspect

result = inspect("view", "stable", True, ("helper.release", "helper.add_other"))
assert result["dominates"] and result["selected"] == "released"
assert result["index"] == 0 and not result["all_usable"]
```

Each case has a baseline route with an empty helper and a selected route. Vary all six event labels through length four, both resources and all three interference assumptions. Include six bypasses and three zero-capacity acquisitions. Each four-byte observation gives structural dominance, the baseline and selected outcomes, and the joint use check. Across 9,339 cases, 217 pass both probes. Among 566 violations, 388 follow a helper release and 178 follow an allowed outside release. The other cases include 4,416 excluded schedules, 4,131 impossible transitions, six bypasses and three unavailable acquisitions.

- `helper.model` builds the Lean proofs, checks the transitive axiom allowance of `propext` and compares the executable model against the independent Python set and queue calculations.
- `helper.rust` compares a [safe Rust caller](../../profiles/lifetime/calls.rs) at optimization levels 0 and 3 with overflow checks. It holds the original [loan](../../profiles/borrow/views.rs) in an option, consumes it on release and checks for absence before reading. Queue calls use the same bounded push for initial acquisition and subsequent producers. A zero-capacity queue refuses the initial ticket before any helper effects.
- `helper.controls` runs three deliberate faults at both optimization levels. Trusting prior acquisition after a successful call hides all 566 violations. Omitting permitted outside effects changes 1,581 observations. Treating zero capacity as unlimited changes all three failed acquisitions into false successes. The driver requires each full faulty transcript. The [regressions](../../tests/test_helper_lifetime.py) cover actor attribution, replacement identities, impossible histories, differing contracts and measurement scope.

This is an experimental comparison of modeled calls. Trust the definitions, kernel, reviewed checkout, observer, toolchains and host. The Rust client replays a serial schedule with explicit guards. It never dereferences a moved reference. General compiler correspondence, unobserved interference, memory ordering, panic paths, nested calls and release qualification remain open. No result changes the source grammar or enters admission.
