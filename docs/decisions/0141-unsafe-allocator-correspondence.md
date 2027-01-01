# 0141 · Bind the unsafe allocator meter to D5 windows

## Decision

B8 checks the reviewed observer used by [D5](0060-buffer-allocation.md).
The unsafe component is the test process's global allocator. Its four callbacks
forward to `System` using the supplied pointer, layout and size where applicable.
Requests increment counters even on failure. Only a successful resize releases
the old size. The meter loads six sequentially consistent counters around each
operation and checks their differences fit in bytes.

`tools/unsafe_allocator_map.py` accepts only the reviewed meter and driver bytes.
Even a comment change needs fresh inspection. The path, callback spans, hashes and
counter order form a diagnostic map. Hashes pin the reviewed interpretation.
They cannot derive Rust semantics. Matching individual tokens missed an inverted
resize guard, discarded return pointer and swapped snapshot fields.

`lean/AllocationMeter.lean` proves that accumulating any finite callback trace
from any initial counts yields a snapshot delta equal to its field totals.
Accepted windows also satisfy the byte and 64-bit bounds in that model. The
`allocation.meter` phase checks twelve histories including both resize outcomes
and boundary controls. The existing D5 process still compares the complete Rust
transcript. It also checks each of 37,875 windows against the Lean results for
each baseline and injected-control build at optimization levels 0 and 3. This
covers calibration, construction, push, iteration, indexing and cleanup on
ordinary exit and caller unwind. The source, model and D5 scopes must match
the measured phases on replay of the current benchmark.

## Limits

Callback histories are expectations. Different histories can share a delta.
These observations assume a single thread, no interfering callbacks, no counter
wrap, valid layouts, the reviewed source interpretation, compiler and host.
Failed resize and overflow cases are model controls. The trial does not induce
allocator failure. No pointer provenance, unsafe-code safety, general resource
bound, production qualification or release claim follows. Standalone replay,
admission and the trusted consumer are unchanged.
