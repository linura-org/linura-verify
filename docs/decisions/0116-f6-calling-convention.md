# 0116 · Check the private F6 calling convention

## Decision

Audit the private F6/x86-64 byte-pair convention independently of its arithmetic
result. The audit binds the three reviewed leaf images to volatile return lanes
AL and DL, preserved registers including BL, the immutable return location and
the eight-byte stack advance. It checks every ordered byte pair for each leaf.

Use the [F6 state](../../lean/F6.lean) and [private convention](0071-native-leaves.md).
The modeled RET loads RIP from the immutable word at entry RSP and
advances RSP by eight. The campaign uses different entry and return
addresses. It checks the original return word, the final RIP, all six
upper 56-bit portions of RAX, RBX, RCX, RDX, RDI and RSI, and the saved
BL, DIL, SIL, RBP and R8 through R15. The upper portions use distinct
nonzero values so swaps and truncations are observable. The exhaustive
input domain covers the two operand bytes with this fixed caller state.
The separate Lean proof covers arbitrary ready caller states.

The original images must preserve every saved register. A same-length image
that changes only the final scratch write to a BL write must retain the same
arithmetic return while being rejected by the saved-register audit. The changed
image is then accepted only as a checked counterexample, never as a valid
caller contract.

The [normal test suite](../../tests/test_f6_calling_convention.py) runs the
[full campaign](../../tools/f6_calling_convention.py). The shared F6 count
already includes all three leaves. Enumerate 65,536 ordered pairs per leaf
and retain only the three counts after all 196,608 comparisons succeed.
Decode each image once. For every input compare both raw return bytes with
the F6 interpreter and with the corresponding control, including faulting
inputs. Only a BL preservation failure counts as the expected rejection.
A changed reply, another register change, a bad return state or missing
coverage fails the campaign.

## Scope and limits

This remains a private modeled convention. It makes no System V ABI, object
file, relocation, loader, hardware, unsafe, asynchronous-interference or
release-qualification claim. The audit consumes the existing F6 images and
decoder; it does not treat matching return values as sufficient evidence.

Reproduce the focused regression with:

```text
python3 -I -B -m unittest discover -s tests -p 'test_f6_calling_convention.py'
```
