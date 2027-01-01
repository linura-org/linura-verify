# 0116 · Check the private F6 calling convention

## Decision

Audit the private F6/x86-64 byte-pair convention independently of its arithmetic
result. The audit binds the three reviewed leaf images to volatile return lanes
AL and DL, preserved registers including BL, the immutable return location and
the eight-byte stack advance. It checks every ordered byte pair for each leaf.

The original images must preserve every saved register. A same-length image
that changes only the final scratch write to a BL write must retain the same
arithmetic return while being rejected by the saved-register audit. The changed
image is then accepted only as a checked counterexample, never as a valid
caller contract.

## Scope and limits

This remains a private modeled convention. It makes no System V ABI, object
file, relocation, loader, hardware, unsafe, asynchronous-interference or
release-qualification claim. The audit consumes the existing F6 images and
decoder; it does not treat matching return values as sufficient evidence.

Reproduce the focused regression with:

```text
python3 -I -B -m unittest discover -s tests -p 'test_f6_calling_convention.py'
```
