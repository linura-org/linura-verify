# 0113 · Check a mutable lease after a helper returns

## Decision

Add a caller-level replay for a mutable lease that crosses a helper call. The
caller acquires a one-byte mutable lease, invokes a helper over a finite route,
and then probes the original handle. A helper release retires that exact lease;
a successful return does not establish that the handle is still usable.

The model distinguishes three outside-interference assumptions. `exclusive`
allows no outside event, `stable` allows an outside addition but not an outside
release of the original lease, and `shared` permits both. Helper effects are
checked under every assumption. A route rejected by its interference contract
is reported as `outside_rely` before evaluating the route.

Reuse the [mutable lease model](0084-mutable-references.md) for both
disjoint bytes. A release request on an already absent lease has no effect.
An addition increments the other byte through its own lease. After the call,
a live original must still read seven and accept a write of forty-two. Both
owner bytes are checked after retirement. These bounded commands differ
from adding a fresh serial in the [shared-view study](0070-helper-lifetime.md).

## Evidence and controls

`tools/mutable_lifetime.py` enumerates 255 bounded routes and emits a canonical
four-byte observation for each. `profiles/mutable_call/lifetime.rs` performs the
same acquisition, helper transition and use at Rust debug and optimized
settings. The replay compares both outputs and retains the exact source
identity. Two controls remove helper retirement or suppress the outside
reliance check; each must match the complete corresponding faulty transcript at both
optimization levels. Of the 255 routes, 34 permit use, 106 retire the lease
and 115 violate the reliance assumption. The controls change 61 and 115
observations respectively. The three `mutable-lifetime` phases bind sources,
tool pins, model, input and expected outputs including both controls.

The test covers helper release, allowed outside addition, forbidden outside
release, shared outside release, malformed routes and the complete corpus. The
result is a finite Rust and Python comparison. The existing mutable model
proof does not prove the helper implementation. It does not prove general Rust lifetime
inference, panic or unwind behavior, unsafe code, concurrency, or platform
qualification.

## Reproduction

Run the repository's pinned offline checks. The focused development test is:

```text
python3 -I -B -m unittest discover -s tests -p 'test_mutable_lifetime.py'
```

The full vertical replay is owned by the repository check driver when the
pinned Rust toolchain is available. The caller, model, input corpus and
negative controls are separate inputs; matching identifiers alone are not
treated as independent replay.
