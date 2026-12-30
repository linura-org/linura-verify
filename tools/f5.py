"""F5/v1 offline binary images of the abstract F4 machine."""

from hashlib import sha256
import json

from tools import a1, f1, f4, native, replay, storage, trust
from tools.benchmark import comparable, phase
from tools.evidence import reference
from tools.repository import require

MODULES = ("F5", "F5Tests", "F5Replay")
TAGS = ("imm", "mov", "add", "sub", "trap.overflow", "trap.underflow", "ble", "jump", "ret")
PHASES = ("f5.encode", "f5.controls", "f5.replay")


def encode(text):
    """Produce a candidate independently. Lean must bind every byte to the reviewed entry."""
    code = f4.decode(text)
    require(len(code) < 65536 and all(i[0] != "ret" for i in code[:-1]), "invalid F5 layout")
    result = bytearray(b"F4\x01" + len(code).to_bytes(2, "little"))
    for op, *args in code:
        regs = payload = 0
        if op in ("imm", "ret"):
            regs = args[0]
        elif op in ("mov", "add", "sub", "ble"):
            regs = args[0] | args[1] << 4
        if op in ("imm", "jump", "ble"):
            payload = args[-1]
        result.extend((TAGS.index(op), regs, payload & 255, payload >> 8))
    return bytes(result)


def validate(observed):
    require({"f4.replay", *PHASES} <= observed.keys(), "missing F5 measurements")
    scope = observed["f5.replay"]
    shared = ("packet", "stack", "machine", "entries")
    prior = observed["f4.replay"]
    require(type(scope) is dict and type(prior) is dict and set(scope) == {*shared, "parent", "checker", "binary"}
            and all(trust.identity(scope[k]) for k in scope if k != "entries")
            and type(scope["entries"]) is int and scope["entries"] > 0
            and all(comparable(scope[k]) == comparable(prior.get(k)) for k in shared)
            and scope["parent"] == prior.get("checker") and scope["checker"] != scope["parent"]
            and all(comparable(observed[name]) == comparable(scope) for name in PHASES),
            "inconsistent F5 measurements")


def exercise(compiler, root, work):
    stage, build, isolated, _ = native.lean_tools(compiler, root / "lean", work)
    names = list(a1.requested(native.ROOT))
    packet = native.read_packet(work / "a1.packet", completed=True)
    stack, images = f1.images(work, names), f1.images(work, names, "F4")
    for module in MODULES[:-1]:
        build(module)
    worker = stage(MODULES[-1])
    modules = (*a1.CHECKER, *f1.MODULES, *f4.MODULES)
    inputs = {f"lean/{m}.lean": (work / f"{m}.lean").read_bytes() for m in modules}
    for path in (*native.DRIVER_INPUTS, "tools/a1.py", "tools/f1.py", "tools/f4.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    parent = replay.identity(inputs)
    inputs.update({f"lean/{m}.lean": (work / f"{m}.lean").read_bytes() for m in MODULES})
    inputs["tools/f5.py"] = (native.ROOT / "tools/f5.py").read_bytes()
    scope = dict(parent=parent, checker=replay.identity(inputs), packet=sha256(packet).hexdigest(),
                 stack=replay.identity(stack), machine=replay.identity(images), entries=len(names))
    with phase("f5.encode", **scope) as detail:
        encoded = {name: encode(text) for name, text in images.items()}
        for name, raw in encoded.items():
            (work / f"{name}.f5").write_bytes(raw)
        scope["binary"] = detail["binary"] = replay.identity(encoded)
    with phase("f5.controls", **scope):
        original = encoded["credit"]
        swapped = encode(images["credit"].replace(b"trap.overflow", b"trap.underflow", 1))
        require(swapped != original and original[-1] == 0, "ineffective F5 controls")
        path = work / "credit.f5"
        try:
            path.write_bytes(original[:-1] + b"\x01")
            a1.replay_packet(work, isolated, worker, packet, "invalid F5 image credit")
            path.write_bytes(swapped)
            a1.replay_packet(work, isolated, worker, packet, "F5 chain credit: kernel rejected proof")
        finally:
            path.write_bytes(original)
    with phase("f5.replay", **scope):
        rows = a1.replay_packet(work, isolated, worker, packet)
        a1.check_rows(rows, names)
    require(f1.images(work, names) == stack and f1.images(work, names, "F4") == images
            and f1.images(work, names, "F5") == encoded, "F5 image changed")
    for key, raw in inputs.items():
        require(storage.read_regular(native.ROOT / key, len(raw), "F5 checker") == raw, "F5 input changed")
    result = dict(profile="F5/v1", **scope, entries_checked=rows,
                  artifacts={name: reference("artifact", raw) for name, raw in encoded.items()})
    print("F5 encoding " + json.dumps(result, sort_keys=True), flush=True)
