# 0019 · Extract a closed Rust call graph

[A4/v1](../../ROADMAP.md#composing-verified-components) discovers the functions in a dedicated source directory. It removes the fixed function names, provider list and graph shape from the extraction path. The [reviewed example](../../profiles/a4/lib.rs) moves a byte toward a goal without crossing it.

## Inspect a crate

Run this from a reviewed checkout with Python 3.10 or later.

```sh
python3 -I -B tools/extract.py profiles/a4 --entry twice --entry backward::pair
```

Point the command at a directory containing `lib.rs` and only its module sources. Repeat `--entry` for each requested root. Names are relative to the crate root. The command reads data only. It emits one JSON object on success. On failure it exits with a diagnostic and emits no partial graph. A root selects a function for analysis and need not be a public API.

For machine-readable errors, add `--diagnostics json` to the [A4 or A5 extraction command](0024-extraction-diagnostics.md). Source errors include the crate-relative file and byte offset on stderr.

The [extractor](../../tools/a4.py) retains every function, even disconnected ones. The report contains ordered roots, exact file references, declaration and use spans, call sites, dependency order and a typed-table input. Offsets are half-open byte ranges in the original UTF-8 file. Call sites name the callee path and list operand slots. Each function starts with slots 0 and 1. Inner calls execute left to right before the enclosing call. Each non-tail return appends one slot. The table numbers callees in dependency order. For each root, `reachable` lists its own index and every transitive callee index in that order. Use `order` to look up their qualified names. An arithmetic leaf records its parameters, locals and expression tree.

## Supported grammar

Use ordinary ASCII identifiers starting with a lowercase letter and continuing with lowercase letters, digits or underscores. Functions take two named `u8` parameters and return `u8`. A body contains typed immutable locals and a final expression. Use either the R0 arithmetic grammar or direct calls throughout a body. Arguments are in-scope variables or nested calls. Paths can be local, module-relative or start with `crate`, `self` or `super`. Functions and modules may be private or public. Modules can be inline or in a matching `name.rs` or `name/mod.rs`. Ordinary comments preserve offsets.

The complete inventory must resolve. Reject missing, ambiguous, inaccessible or extra modules, local indirection, unresolved arguments and recursive components. Imports, attributes, macros, generated code, methods, generics, additional types, computed arithmetic arguments and arbitrary Cargo layouts remain outside this profile. Extraction does not run rustc or establish Rust validity.

Limits are 32 files, 64 KiB per file, 256 KiB total, 128 items, module depth 16, 64-byte identifiers, call nesting 32, 64 expressions or call sites per function and 4,096 expanded invocations per entry. Count repeated edges separately. The existing arithmetic parser also bounds expression depth. A resource limit cannot establish a successful check.

## What the full build checks

1. [The driver](../../tools/a4_checks.py) independently selects a reviewed crate and requirements for all its functions. It stages exact files and runs the pinned Rust front end. Only this reviewed workload enters the executable harness.
2. [Lean](../../lean/A4.lean) decodes arithmetic expressions with the existing model decoder. It reconstructs [F2](0018-call-lowering.md) tables with bounded variable and callee indices. The [worker](../../lean/A4Replay.lean) builds a kernel term using fixed constructors and data literals. It checks the ordered names, exact image and complete observation relation for the decoded table. Forward edges fail decoding. Substitution and renaming must fail against the unchanged image without publishing findings.
3. Compare every function over all ordered byte pairs with an independent formula, the typed target and Rust at optimization levels 0 and 3. Recheck the staged sources and original graph. The diagnostic subject binds roots, files, resolved slots, checker and build configuration.

The kernel theorem begins at the decoded table. Parsing Rust, name resolution, normalization, export mapping and the Rust harness remain review assumptions. This experiment issues no admission or production decision. A future front end needs a checked source correspondence argument before moving that boundary.
