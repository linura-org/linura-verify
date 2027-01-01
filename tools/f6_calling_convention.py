"""Audit the private F6 calling convention over the reviewed byte images."""

from tools import f6
from tools.repository import require

SAVED = ("bl", "dil", "sil", "rbp", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15")
VOLATILE = ("al", "cl", "dl")
RETURNS = ("al", "dl")
STACK_STEP = 8


def initial(x, y):
    require(type(x) is int and type(y) is int and 0 <= x < 256 and 0 <= y < 256, "invalid F6 operands")
    return dict(al=251, cl=253, dl=255, bl=37, dil=x, sil=y,
                rbp=41, r8=42, r9=43, r10=44, r11=45, r12=46, r13=47, r14=48, r15=49,
                rsp=4096, rip=8192)


def execute(image, x, y):
    return _execute(f6.decode(image), initial(x, y))


def _execute(ops, before):
    state = before.copy()
    carry = 1
    for op in ops:
        if op == "left":
            state["al"] = state["dil"]
        elif op == "right":
            state["cl"] = state["sil"]
        elif op == "add":
            carry, state["al"] = divmod(state["al"] + state["cl"], 256)
        elif op == "sub":
            carry = int(state["al"] < state["cl"])
            state["al"] = (state["al"] - state["cl"]) & 255
        elif op == "carry":
            state["dl"] = carry
        elif op == "double":
            carry, state["dl"] = divmod(2 * state["dl"], 256)
        elif op == "zero":
            state["dl"] = 0
        elif op == "scratch":
            state["cl"] = 0
        elif op == "saved":
            state["bl"] = 0
        else:
            raise ValueError("unsupported F6 operation")
    state["rsp"] += STACK_STEP
    return state


class SavedByteClobber(ValueError):
    """Only BL changed among the preserved registers."""


def audit(image, x, y, *, changed=False):
    before = initial(x, y)
    return _audit_state(before, _execute(f6.decode(image), before), changed=changed)


def _audit_state(before, after, *, changed=False):
    require(type(changed) is bool, "invalid audit mode")
    require(after["rsp"] == before["rsp"] + STACK_STEP and after["rip"] == before["rip"],
            "return state changed")
    require(all(type(after[k]) is int and 0 <= after[k] < 256 for k in RETURNS), "invalid return lane")
    for name in SAVED:
        if name != "bl":
            require(after[name] == before[name], f"preserved register changed: {name}")
    if changed:
        require(after["bl"] == 0 and before["bl"] != 0, "clobber control ineffective")
    elif after["bl"] != before["bl"]:
        raise SavedByteClobber("preserved register changed: bl")
    return tuple(after[name] for name in RETURNS), tuple(after[name] for name in SAVED)


def _check_pair(original, control, x, y):
    """Compare both raw return bytes even when the arithmetic reports a fault."""
    before = initial(x, y)
    returned, _ = _audit_state(before, _execute(original, before))
    require(returned == f6.interpret(original, x, y)[:2], "return mismatch")
    after = _execute(control, before)
    try:
        _audit_state(before, after)
    except SavedByteClobber:
        pass
    else:
        raise ValueError("saved-register clobber was not detected")
    reply, _ = _audit_state(before, after, changed=True)
    require(reply == returned == f6.interpret(control, x, y)[:2], "clobber changed reply")


def campaign():
    """Stream the complete domain and report counts only after all checks pass."""
    require(f6.ENTRIES == ("add", "sub", "wrap") and f6.PAIRS == len(f6.ENTRIES) * 256**2,
            "incomplete convention domain")
    counts = {}
    for name in f6.ENTRIES:
        image = f6.lower(f6.leaf(name))
        changed = f6.clobber(image)
        require(image.endswith(b"\xb1\x00\xc3") and changed == image[:-3] + b"\xb3\x00\xc3",
                "wrong clobber image")
        original, control = f6.decode(image), f6.decode(changed)
        count = 0
        for x in range(256):
            for y in range(256):
                require(x * 256 + y == count, "out-of-order convention pair")
                _check_pair(original, control, x, y)
                count += 1
        require(count == 256**2, "incomplete convention leaf")
        counts[name] = count
    require(sum(counts.values()) == f6.PAIRS, "incomplete convention campaign")
    return counts
