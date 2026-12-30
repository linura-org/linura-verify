# 0048 · Cross-check equivalent scalar surface forms

A shared extractor error can affect both an expression and its early-return equivalent. The [paired driver](../../tools/scalar_pairs.py) generates two small crates from the same frozen requirements. Each entry binds a local, adds one on an upward step and subtracts one otherwise. One crate selects an expression. The other returns early. The input type determines the checked range. Both crates include one extra function outside the requested roots.

## Compare three representations

1. Compare the complete A5 and A6 tables independently against the specified wire operations, including declaration types, local and parameter slots, return order and the disconnected function. Use the reviewed numeric tags directly. Alter an arithmetic operation and the disconnected literal in separate checks.
2. Run the [linked comparison](../../lean/ScalarPairs.lean) over both tables. Existing Lean decoders and typed interpreters compare each result with F3 execution. Require both profiles to agree on the exact sequence of values, overflows and underflows. Compare the result separately with unbounded Python arithmetic.
3. Compile both generated Rust programs at optimization levels 0 and 3 with overflow checks enabled. Compare each value and the presence of a panic. The Rust harness groups both arithmetic faults under the same observation. Lean and Python distinguish them.

Run `make check` and retain the three `scalar.*` measurement rows. Each surface form runs 1,105 cases. Both directions cover the full signed and unsigned 8-bit domains. At 16, 32, 64 and 128 bits they cover both extrema, their immediate neighbors, zero and one. Each profile encounters ten overflows and ten underflows. The disconnected function also executes. The [regressions](../../tests/test_scalar_pairs.py) run under `make design`.

## Limits

This differential experiment checks one template family. Both profiles share parsing and lowering components. The reference tables and mathematical oracle are reviewed separately from those components but run in the same Python process. Trust the harness, toolchains and host. No Rust equivalence theorem, general extraction proof or admission result follows from matching this finite corpus.
