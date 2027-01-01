# 0122 · Revalidate relocated image eligibility before modeled use

> **Scope.** This decision advances F7 and its S4 boundary. It is a bounded
> diagnostic revalidation model, not a native loader or hardware qualification.

## Decision

Before a retained relocated image is used, compare the retained and current
image root, manifest root, entry, load base, target, runtime, toolchain,
policy epoch and source root. Any difference is an explicit gap. A current
revocation flag also withholds use. The comparison is fail-closed and keeps
all detected gaps rather than allowing one successful field to mask another.

The eleven-field `linura-verify.load-eligibility/v1` record requires six
nonzero lowercase 64-digit hexadecimal identities, a nonzero lowercase
40-digit toolchain revision, a printable entry of 1–128 characters without
edge whitespace and a boolean revocation flag. Use the existing F7 address
bounds and page alignment. A withdrawn baseline cannot be revived by
clearing its flag. Require a fresh baseline. Record the old and current
values of each gap, including one revocation gap if either flag is set.

The [observation helper](../../tools/load_eligibility.py) calls the existing
[inert reconstruction](0094-object-relocation-loading.md) with ordered object,
relation and manifest pins supplied independently by the consumer. Derive
the image, manifest, entry and load base from that check. Reject context
fields that attempt to supply any of them. The context supplies the target,
runtime, toolchain, policy epoch digest, source root and revocation flag.
The digest labels the epoch. It cannot establish freshness or ordering.
The comparison alone cannot authenticate a record or reconstruct a link.
The [modeled F6 use](0095-relocated-leaf-use.md) still checks its own
operands, image, time window and available capacity.

## Evidence boundary

`tools/load_eligibility.py` does not invoke a linker, loader or instruction,
and its `INCONCLUSIVE` diagnostic cannot authorize execution or qualify F7,
S4 or V7. The existing inert relocation model remains responsible for
manifest reconstruction. A future native integration must bind these fields
to exact loader inputs and independently retained target evidence.

The [tests](../../tests/test_load_eligibility.py) cover all 2,048 combinations
of scope drift and revocation, malformed records on either side and a
relocated F6 vector with independent pins. A matching record is a necessary
diagnostic condition only. Run the focused suite with
`python3 -I -B tests/test_load_eligibility.py` and the full offline suite
with `make check`.
