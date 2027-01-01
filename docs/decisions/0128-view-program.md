# 0128 · Check shared Rust views against bounded owner spans

[Shared loans](0044-shared-views.md) and [scoped reborrowing](0082-span-reborrow.md)
already account for live and expired handles. A program can obey Rust
lifetimes and still return the wrong range. Check the expressions of the
[shared implementation](../../profiles/borrow/views.rs) against those
two models and keep their original compiler controls.

## Projection

The [A9 adapter](../../tools/view_program.py) reuses the bounded scanner
for the recursive parser. It reads the complete module, including the
lifetime signatures, owner and receiver bindings, checked addition,
exclusive-end range, child arguments, release receiver and both results
of a mutable get. The receiver of a subloan supplies the current parent.
Resolve method parameters and let bindings in their defining scope.
Reject unresolved names, shadowing, extra items and unsupported library
operations. No arbitrary attributes, raw pointers or macros are allowed.

## Proof obligations

[ViewProgram](../../lean/ViewProgram.lean) accepts either order of the
addition operands. It checks the sum against a supplied machine maximum
before attempting the half-open range. For any representable owner length,
overflow and an unrepresentable range must both fail. A valid range yields
the original start and count, including an empty view at the endpoint.

* Flat acquisition agrees with the existing live owner registry.
* Child acquisition agrees with the A11 transition in the current window.
  The length of that window is the bound even if further owner bytes exist.
* On a live loan the projected read uses the translated owner byte or
  returns no value. A consuming release retires its key.
* The update interpretation requires exclusive access. An out-of-bounds
  index returns false and leaves storage unchanged. A valid index stores
  the supplied value and returns true.

Audit each root under the existing propositional extensionality allowance.
The proof treats the registry and exclusive access as caller obligations.
Rust does not store these logical serial numbers. Extraction, type and
lifetime checks, library behavior and compiler fidelity remain assumed.

## Controls

Run `python3 -I -B tests/test_view_program.py` for the
[projection and measurement controls](../../tests/test_view_program.py).
Run `make check` for Lean, Rust and diagnostics. Require all 24,400 flat
histories, 15,170 nested histories, maximum-index checks and both sets of
lifetime diagnostics. The `borrow.correspondence` phase binds both
subjects, the extracted programs, decisions and [Rust witnesses](../../tools/view_cases.rs).
The original, reversed checked addition and renamed count must pass.
Reject both duplicated operands, a zero range origin, two wrong child
arguments, a fixed read, a fixed write, a wrong stored byte, either
inverted result and a borrowed release receiver. At both optimization
levels the first ten refusals have concrete observable differences. The
last preserves the example bytes but allows a reuse that the real
consuming receiver rejects with E0382.

The projection covers the safe slice wrapper at L2. It establishes no
general borrow inference, simultaneous mutable subloan support, arbitrary
Rust source correspondence or release qualification.
