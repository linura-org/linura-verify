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
    state = initial(x, y)
    carry = 1
    for op in f6.decode(image):
        if op == "left":
            state["al"] = x
        elif op == "right":
            state["cl"] = y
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


def audit(image, x, y, *, changed=False):
    before = initial(x, y)
    after = execute(image, x, y)
    require(after["rsp"] == before["rsp"] + STACK_STEP and after["rip"] == before["rip"],
            "return state changed")
    require(after["al"] in range(256) and after["dl"] in range(256), "invalid return lane")
    for name in SAVED:
        if changed and name == "bl":
            require(after[name] != before[name], "clobber control ineffective")
        else:
            require(after[name] == before[name], f"preserved register changed: {name}")
    return tuple(after[name] for name in RETURNS), tuple(after[name] for name in SAVED)


def campaign():
    original = {name: f6.lower(f6.leaf(name)) for name in f6.ENTRIES}
    changed = {name: f6.clobber(image) for name, image in original.items()}
    rows = []
    for name in f6.ENTRIES:
        for x in range(256):
            for y in range(256):
                returned, saved = audit(original[name], x, y)
                require(returned == f6.interpret(f6.decode(original[name]), x, y)[:2], "return mismatch")
                try:
                    audit(changed[name], x, y)
                except ValueError:
                    pass
                else:
                    raise ValueError("saved-register clobber was not detected")
                audit(changed[name], x, y, changed=True)
                rows.append((name, x, y, returned, saved))
    require(len(rows) == len(f6.ENTRIES) * f6.PAIRS, "incomplete convention campaign")
    return rows
