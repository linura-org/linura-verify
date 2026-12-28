# ADR 0002 — A closed arithmetic subset

Proposed for S0.1. The [arithmetic contract](../first-profile.md) defines the exact scope.

## Context

The first checker needs a statement that two independent implementations can reconstruct. A successful proof about an expression tree says little about a file if the translation drops a binding, changes an operator or swaps two arguments. Swapping the arguments to saturating addition preserves every output.

## Decision

Use two subjects. M0 is a finite expression tree with positional references. R0 is the original source under a restricted Rust 2024 grammar with overflow checks enabled. Require both structural correspondence and preservation of behavior for R0. Require the five model obligations for each function even when one theorem could imply several of them.

Keep the arithmetic specification independent of the chosen algorithm. Saturation uses a mathematical sum. Clamped subtraction uses a mathematical difference and detects reversed bindings. Checked byte operations in the model can fail before a result is produced.

## Consequences

A translator may not silently optimize or commute operands. An equivalent implementation can be checked against the same mathematical contract using a new binding to its own source. More permissive translations will need a separate checked relation. A general Rust parser, a complete crate graph and compiler equivalence are outside this revision.

The fixture notation is a way to compare implementations during development. The proof kernel must independently check the theorems. S0.2 defines evidence encoding. S1 and S2 address model proofs and source correspondence respectively.
