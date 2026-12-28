# 0004 · Build the arithmetic fixtures offline

Proposed for [S0.3](../../ROADMAP.md#first-release).

Use one unpublished Cargo workspace and the Lean distribution's own modules. The checked-in Rust source units must match the reviewed examples byte for byte. A separate Rust driver handles I/O, which lies outside R0. Lean expresses the expected results with natural-number arithmetic. Python checks both outputs against the established examples.

A Python-only suite could miss errors in the actual Rust build. Adding proof libraries or a Rust-to-Lean translator now would expand the trusted inputs before the statements and import procedure have been tested. The [build](../engineering.md#offline-build) needs neither. Compiler setup is explicit so an offline check cannot quietly repair a missing tool by downloading it.

The first build target is Linux x86-64 with glibc. The full test costs two Rust builds, a Lean module build and three comparisons over a small finite domain. It establishes repeatability of the fixture results on that host. The model proofs, kernel replay, source correspondence and any choice of proof encoding require separate evidence.

Cache the compressed Lean release and verify it on every build. Reusing an extracted directory by version alone accepts an incomplete installation or a changed file with the same version string. Rechecking just the executable also leaves imported modules outside the check. A fresh extraction costs temporary space and time but covers the entire distribution with one upstream digest. Rust remains a local rustup installation selected by exact release and host.
