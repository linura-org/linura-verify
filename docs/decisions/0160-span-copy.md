# 0160 · Copy disjoint spans through live ordered leases

## Decision

Use the [A10 ordered pair](0131-mutable-selection.md) to implement a checked [whole-span copy](../../profiles/span_copy/copying.rs). Grant bits and single writes alone cannot establish that the final destination contains the original source in order, or that a refusal leaves the whole owner intact.

Both requests give a start and count in the same live, initially unborrowed owner. Reject unequal counts before acquisition. Require both grants before the first write. The existing checked endpoints and directional split decide whether both grants are possible. Equal, empty spans at any valid position can succeed. Touching positive spans can succeed. Overlapping positive spans, including identical spans, fail. A one-sided grant cannot start the loop.

Read each element of the original source lease from the current owner. Write it to the same relative index of the destination. Release both leases before observing the result. The Rust client uses no temporary payload array. It relies on the checked grants to make every element access succeed. Failure of an internal assertion is a failed experiment. No recovery guarantee applies after an unexpected panic.

## Model

The [copy kernel](../../lean/SpanCopy.lean) works over arbitrary initialized elements. Its forward loop uses the same [write semantics](../../lean/MutableViews.lean) at every destination index. It reads from the latest state at each iteration.

* `outside` preserves every index outside the destination at every loop prefix.
* `preserved` specializes that result using the existing separation proof. A live source read still returns the original element.
* `written` and `copied` retain the copied prefix and establish the complete final destination.

The [checked caller](../../lean/SpanCopyTests.lean) restricts the model to a live, unborrowed owner. `eligibility` equates its decision to equal lengths and two successful ordered registry borrows for owners within the machine maximum. `refused` preserves the complete initial owner. `granted` carries a successful split to the bytewise result for every fitting pair. Audit all roots under the existing propositional extensionality allowance. The [pair interpreter](../../lean/PairProgram.lean) is shared with the [unchanged split trial](../../lean/PairTests.lean).

## Replay

Run `python3 -IB -m unittest discover -s tests -p test_span_copy.py` for the [regressions](../../tests/test_span_copy.py). Use `make check` with the repository pins for both actual compilers and the previous lease campaigns. Retain all 2,278 ordered requests and add 40 cases covering both spatial orders, the owner boundary, an overlapping midpoint and 64-bit overflow. The largest owner has 256 distinct byte values. The [Rust driver](../../profiles/span_copy/replay.rs) also exercises repeated values and chained copies.

The independent [snapshot comparison](../../tools/span_copy.py) predicts the status byte and complete owner after each request. Require all 15,336 bytes of each stream at optimization levels 0 and 3. The original and equivalent destination-length loop both accept 105 requests, including 59 valid empty copies. The following edits must reproduce their distinct predicted streams.

| Edit | Changed rows | First zero-based row |
| --- | ---: | ---: |
| Stop one byte early | 46 | 118 |
| Reverse source reads | 18 | 1064 |
| Write only destination index zero | 18 | 1064 |
| Swap source and destination | 46 | 118 |
| Reject empty requests | 59 | 0 |
| Report success for unequal lengths | 1838 | 1 |

The first four controls preserve the status byte. Keep the I1 `mutable.copy` phase bound to the exact `mutable.selection` projection and the original source mapping. Require fresh comparisons after changing the implementation, caller, model or workload.

## Limits

L2 and L4 cover the modeled disjoint spans and the checked caller. The closed projection recognizes the reviewed spelling and only the stated edits. Trust extraction, standard-library split and indexing semantics, instrumentation, compilers and the host. The state models observations before acquisition and after release. Loan serial allocation and retirement during the actual call remain separate from this element-copy theorem. No overlapping move, lifetime inference, concurrency, panic recovery, independent reproduction or production qualification follows. Q05 and Q21 motivate subject and argument-binding controls. R0 admission and V1–V7 remain unchanged.
