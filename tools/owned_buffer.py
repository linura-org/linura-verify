"""Track individual owners through transfer, rejection and normal cleanup."""

from itertools import product

from tools import fixed_buffer, native
from tools.repository import require

MODEL = (*fixed_buffer.MODEL[:-1], "OwnedBuffer", "OwnerKernel", "OwnedBufferTests")
RUST = ("owned.rs", "corpus.rs")
DRIVERS = (*fixed_buffer.DRIVERS, "tools/owned_buffer.py")
FIXTURE = fixed_buffer.Fixture("ownership", "Owned buffer", MODEL, RUST, DRIVERS, "owners.bin")
COUNTS = dict(cases=1825, issued=1540, early=1510, leaks=532, exchanges=89)
POP, PUSH, STOP = range(3)


def cases():
    for capacity in (0, 1, 2, 4, 8):
        for size in range(6):
            for ops in product((POP, PUSH, STOP), repeat=size):
                yield capacity, bytes(ops)
        # Fill and reject, drain and underflow, then refill the same storage.
        cycle = [PUSH] * (capacity + 1) + [POP] * (capacity + 1)
        yield capacity, bytes(cycle + [PUSH] * capacity + [STOP, PUSH])


def observe(capacity, ops, *, leak=False, swap=False):
    """Predict all public states and destructor calls using a stack of owner IDs."""
    stack, dropped, out = [], [], bytearray()
    for token, op in enumerate(ops, 1):
        if op == STOP:
            break
        if op == POP:
            returned = stack.pop() if stack else 0
        elif op == PUSH:
            if len(stack) < capacity:
                stack.append(token)
                returned = 0
            elif swap and stack:
                stack[-1], returned = token, stack[-1]
            else:
                returned = token
        else:
            raise ValueError("invalid owner command")
        out.extend((returned, len(stack), *stack))
        if returned:
            dropped.append(returned)
    if not leak:
        dropped.extend(reversed(stack))
    out.extend((len(dropped), *dropped))
    return bytes(out)


def corpus():
    inputs, good, leaked, swapped = (bytearray() for _ in range(4))
    counts = dict(cases=0, issued=0, early=0, leaks=0, exchanges=0)
    for capacity, ops in cases():
        inputs.extend((capacity, len(ops), *ops))
        answer = observe(capacity, ops)
        leak = observe(capacity, ops, leak=True)
        swap = observe(capacity, ops, swap=True)
        good.extend(answer)
        leaked.extend(leak)
        swapped.extend(swap)
        counts["cases"] += 1
        counts["issued"] += ops.partition(bytes([STOP]))[0].count(PUSH)
        counts["early"] += STOP in ops
        counts["leaks"] += leak != answer
        counts["exchanges"] += swap != answer
    require(counts == COUNTS, "incomplete owner scripts")
    require(max(map(len, (inputs, good, leaked, swapped))) <= native.MAX_PACKET, "oversized owner corpus")
    return bytes(inputs), bytes(good), bytes(leaked), bytes(swapped), counts


def controls(source):
    for original, changed in (
        (b"drop(value);", b"std::mem::forget(value);"),
        (b"return Err(value);", b"if let Some(last) = self.slots.last_mut() { "
                                b"return Err(last.replace(value).unwrap()); } return Err(value);"),
    ):
        require(source.count(original) == 1, "review the ownership control")
        yield source.replace(original, changed)


def validate(observed):
    fixed_buffer.validate_phases(observed, FIXTURE.phases(), COUNTS)


def exercise(compiler, root, work, run):
    from tools import owner_move, owner_program
    fixed_buffer.run_fixture(compiler, root, work, run, FIXTURE, corpus(), controls,
                             projection=owner_program.exercise)
    owner_move.exercise(compiler, root, work, run)
