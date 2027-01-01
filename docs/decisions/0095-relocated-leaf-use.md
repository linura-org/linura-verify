# 0095 · Recheck the load window at a simulated F6 call

> **Current cross-reference.** [F7](0094-object-relocation-loading.md) revalidates the load window at use. [F6](0071-native-leaves.md) supplies the modeled leaf behavior. This modeled call is a prerequisite for F9. Full source-to-native composition remains open.

## Decision

A previously checked [F6 leaf](0071-native-leaves.md) may still replay when
the current platform can no longer hold its [relocated image](0094-object-relocation-loading.md).
Separate the historical byte check from a new modeled call. This extends
the [G1 withdrawal experiment](0073-platform-premise-withdrawal.md) to a
different target and premise.

The [consumer](../../tools/f6_use.py) constructs a vector with one eight-byte
little-endian absolute address, eight zero padding bytes and the unmodified
leaf. The vector points to the exact export at the page-aligned base plus
16. The consumer computes the object and relation digests and manifest
commitment from its reviewed F5 parent and lowering. It rebuilds the
submitted link against those pins and checks the vector, padding and code.
A digest identifies the relation inputs. It cannot prove the relation.

Each request binds the profile, ABI, checker, Lean pins, inventory,
manifest including base and entry, action and operands. Only the consumer
supplies observations of contiguous bytes available from that base.
Both observations must cover the full image under the same positive epoch.
Issue times and clocks may stay equal or advance. The validity window
includes issue and excludes expiry. A fresh observation may replace an
expired one. Changing epoch requires a new initial check. Invalid records
raise an error. A missing premise yields no simulated result.

## Proof boundary

[Use.guarded](../../lean/F6Use.lean) specializes the existing preservation
proof to one atomic simulated use. For each certified image, a stable
request at the relocated PC with the required F6 initial state yields
the F5 observation and preserves caller state. When the guard fails,
simulation yields no state. [The isolated worker](../../lean/F6Replay.lean)
checks a second proof against each exact positive source and image under
the original axiom policy. All existing clobber refutations remain mandatory.

The Lean request represents the consumer's validated scope and extracted
leaf. The theorem assumes the scope binding, address layout and authentic
observations. The Python driver checks the concrete layout, bounded fields
and operand binding. Its correspondence to Lean remains unproved. The
new checker inputs change the diagnostic identity. The repository inventory
also changes the shared driver digest. Follow the [local migration
procedure](0010-local-trust.md#migration-and-evaluation) before policy-bound
evaluation. There is no operating-system loader, hardware observation or
permission to execute code.

## Reproduction

Run `python3 -I -B tools/f6_use.py` for the diagnostic, then `make check`
for isolated kernel replay and the full F6 controls. The latter passes the
checked positive fragments into the same calculation in `f6.controls`.
At base 0x4000, narrow the available 32 bytes to 30 with operands 255 and 1.

| Leaf | Bytes including vector | Result at use |
| --- | ---: | --- |
| add | 30 | Overflow flag, low byte 0 |
| sub | 32 | Withheld |
| wrap | 29 | Success, byte 0 |

Reconstruct all three historical links in reverse order without current
platform observations. [Regressions](../../tests/test_f6_use.py) cover
rolled-back observations, changed operands with the same result, action
changes and valid code with a saved-register clobber. The full build still
requires independent M0 and R0 replay. This diagnostic leaves every release
case and gate pending, including Q13 and Q20. It cannot establish independent
accounts, authentic clocks or availability throughout an execution interval.
