# 0122 · Revalidate relocated image eligibility before modeled use

> **Scope.** This decision advances F7 and its S4 boundary. It is a bounded
> diagnostic revalidation model, not a native loader or hardware qualification.

## Decision

Before a retained relocated image is used, compare the retained and current
image root, manifest root, entry, load base, target, runtime, toolchain,
policy epoch and source root. Any difference is an explicit gap. A current
revocation flag also withholds use. The comparison is fail-closed and keeps
all detected gaps rather than allowing one successful field to mask another.

The record requires a complete format, non-zero digest identities, an aligned
load base, a full toolchain identity and a boolean revocation field. The model
does not infer whether a digest identifies the claimed bytes or whether a host
is authentic; those are external evidence obligations.

## Evidence boundary

`tools/load_eligibility.py` does not invoke a linker, loader or instruction,
and its `INCONCLUSIVE` diagnostic cannot authorize execution or qualify F7,
S4 or V7. The existing inert relocation model remains responsible for
manifest reconstruction. A future native integration must bind these fields
to exact loader inputs and independently retained target evidence.

The tests cover unchanged inputs, image and manifest drift, target/runtime/
policy changes, revocation, entry/base/toolchain/source drift and malformed
records. A matching record is a necessary diagnostic condition only.
