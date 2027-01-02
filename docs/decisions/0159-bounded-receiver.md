# 0159 · Bind field reports within the continuation budget

## Decision

The [A14 checked reader](0152-bound-payloads.md) compares a decoded packet with a fresh recursive scan. Its caller cannot specify a continuation budget. The [D6 explicit stack](0154-blocked-descent.md) reports a blocked descent, but alone it cannot establish a relationship to the packet or expose a checked payload. Keep both consumers and add a [bounded reader](../../profiles/field_wire/limited.rs) for callers requiring both properties.

Traverse the current slice once with the explicit stack and the supplied slot limit. If this succeeds, reconstruct borrowed views only from the traversal's source offsets and sizes. Use checked addition and slice access for each payload. The [original comparator](../../profiles/field_wire/binding.rs) now serves both readers and still checks count, order, depth, absolute offset, size and terminal.

| Result | Meaning |
| --- | --- |
| `Err(Blocked)` | An actual descent requires another slot. Return its parent header, remaining depth and local requirement before interpreting the packet. Publish no views. |
| `Ok(None)` | The traversal fits but there is no complete matching record or a view cannot be reconstructed. Publish no views. |
| `Ok(Some(report))` | Exactly one packet matches. Return the current views and terminal, including the actual prefix and first fault on a matching parser error. |

For `00 00 04 00 02 00 fe ff` at depth two, a zero budget blocks at header zero. A one-slot budget blocks at header four. Two slots allow the matching overflow diagnostic at offset six. A truncated packet gives the same two earlier refusals, followed by a mismatch. A blocked result makes no assertion about packet validity.

## Checked boundary

The [model](../../lean/FieldBinding.lean) describes the early stop by the first unfunded descent of the current parse. It composes the prior field and terminal checks with the exact logical continuation requirement.

* `matchIff` characterizes success by peak coverage and exact reconstruction of a single record.
* `withhold` makes refusal independent of every packet. The reported header is genuine and needs one additional slot.
* `retry` preserves both matches and mismatches above the peak for the same source, depth and packet.
* `publish` supplies the bounded grammar, complete read and a genuine source span with pointwise byte equality for every returned field.
* `complete` transports an approved linked scanner and writer to this receiver at precisely the sufficient budgets, for byte depth and input lengths below 2³².

Audit these roots with only propositional extensionality allowed. The model describes a complete traversal to locate a refusal. Rust stops at the blocked header and does not recursively rescan in the bounded operation. The test harness calls both readers to check agreement.

## Replay

Run `python3 -IB tests/test_limited_binding.py` for the [regressions](../../tests/test_limited_binding.py) and `make check` for the full offline campaign. Keep every earlier receiver test, including five comparison omissions. The [comparison](../../tools/limited_binding.py) uses the exact original 16,153 reports and 57,633 modified packets. For every packet try every budget from zero through the peak determined independently from absolute payload ends. This gives 91,446 calls.

* Require 17,660 refusals, including 15,415 on modified packets. The remaining calls accept all 16,153 genuine reports and refuse all 57,633 modifications as mismatches.
* Check the Lean decisions and refusal coordinates in the same execution as the original payload observations. The combined transcript has 986,000 bytes. Keep each input and output below one MiB.
* At Rust optimization levels 0 and 3, check all 4,313 views against the old receiver for depth, offset, pointer identity, size and bytes. Use the same input allocation for both. Check all terminals. The [driver](../../profiles/field_wire/within.rs) also checks truncated and concatenated records, oversized budgets, empty views and same-shape payload changes.
* Giving the reader an extra slot prematurely accepts 1,909 valid packets. Of these, 1,642 describe a parser fault. Replacing resource refusal by ordinary mismatch obscures all 17,660 refusals. Borrowing from the header preserves metadata but changes the recorded observations of all 2,372 nonempty field lists. Pointer identity detects this even for zero-length payloads.

Bind the original and extended campaigns in I1. Require `sequence.limited` to reference the current `sequence.payloads` projection and the exact slot and refusal subjects. Its Rust time is included in the enclosing payload phase.

## Limits

Trust the closed source mappings, extraction, compiler, host, standard library and pointer observations. The projection recognizes only the reviewed adapter and three individual edits. No packet can authenticate past payload contents. The budget counts suspended suffixes. The fixed stack array, heap allocations for fields, packet size, latency and system stack remain separate obligations. No admission changes or production qualification follow from these L2, L4 and L6 experiments.
