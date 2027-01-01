# 0097 · Preserve independent repeats of compiled scalar calls

> **Current cross-reference.** G3 compares the repeated [scalar traces](0072-comparable-execution-traces.md). [G4](0100-independent-target-evidence.md) separately addresses evidence about the target.

## Decision

Keep the native side of the [scalar trace experiment](0072-comparable-execution-traces.md)
as a bounded, reproducible record. A single stream digest hides the location
of a disagreement. The [collector](../../tools/trace_repeat.py) retains the
actual ordered calls for each template and optimization level. The normal
build and the repeat share the compilation matrix and host checks. Only
the full build checks the linked Lean execution and Q09 substitution.
All release and portability claims stay open.

## Collect outside the proof path

Review the checkout, compiler installation and environment first. Follow
[local setup](../../CONTRIBUTING.md#local-checks) on a disposable Linux x86-64
host with the pinned Rust compiler and a C linker. Give each run a distinct
nonsecret 64-character lowercase hex identifier and each collection site a
stable pseudonymous identifier in the same format. Record the provenance
of each identifier independently, outside the capture directory.

```sh
python3 -I -B tools/trace_repeat.py capture "$RUN_ID" > first.json
sha256sum first.json
```

Record the exit code before hashing. Status 0 means the native streams met
the local expectations. Status 5 retains divergent observations for review.
Status 2 means collection failed. Discard incomplete files. Preserve the
digest of each complete file through a separate trusted channel. Repeat
from the same reviewed inputs on the other host using a fresh run identifier.
Reproduce the full offline suite separately with `make check`.

The collector compiles only repository-owned templates in fresh temporary
directories. It retains the target, compiler version digest, release pin,
CPU features, flags, generated input and harness identities, host kernel,
Python version, image digests and raw ASCII observations. The stream names
are `plain0`, `plain3`, `early0`, `early3`, `injected3` and `reduced3`.
Each ordinary run covers 1,105 calls. The deliberate observer fault at
position 592 and the one-call reduction must both print the wrong zero.
Their absence is a discrepancy. Treat kernel identifiers and raw records as
potentially sensitive.

## Compare under consumer control

Classify a collection site as `physical`, `simulation` or `unverified`
using independently reviewed evidence. Do not infer the classification from
a kernel string. Use `unverified` for ordinary hosted or virtual runners
without independent evidence. For an unavailable second target, omit all
four repeat arguments. The gap then remains explicit.

```sh
python3 -I -B tools/trace_repeat.py compare \
  first.json "$FIRST_PIN" unverified "$FIRST_SITE" \
  second.json "$SECOND_PIN" unverified "$SECOND_SITE"
```

The reader accepts only bounded regular files with canonical bytes matching
the external pins. It reconstructs the matrix and expected coordinates from
the local checkout. Compare each side independently with the arithmetic
oracle and compare both streams with each other. Preserve the first differing
event per build including missing or truncated output. Two matching wrong
runs still have oracle gaps. Image or compiler drift, a shared collection
site and a reused run identifier are separate findings. A malformed record
exits 2 without a report. A complete report always exits 5 and remains
`INCONCLUSIVE`, including a match on two reported physical hosts.

A replay file is untrusted data and never supplies source code, arguments to
a compiler or a path to execute. The checkout, tools, clock, actual hosts
and provenance of the records remain external assumptions. This comparison
cannot establish independent collection, hardware identity or portability
to another architecture. No record enters proof replay or admission.
