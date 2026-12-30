"""Experimental byte register machine. Only the exact Lean image chain is certified."""

from hashlib import sha256
import json

from tools import a1, f1, native, replay, storage
from tools.benchmark import phase
from tools.evidence import reference
from tools.repository import require

MODULES = ("F4", "F4Artifact", "F4Tests", "F4Corpus", "F4Replay")
PROFILE = "F4/v1"
LIMITS = {"imm": (16, 256), "mov": (16, 16), "add": (16, 16), "sub": (16, 16),
          "trap.overflow": (), "trap.underflow": (), "ret": (16,)}


def decode(data):
    """An independent reader for the differential test. Check even skipped code."""
    lines = data.decode("ascii").split("\n")
    require(len(lines) >= 3 and lines[0] == PROFILE and not lines[-1], "invalid F4 framing")
    code = []
    for pc, line in enumerate(lines[1:-1]):
        op, *tokens = line.split(" ")
        remaining = len(lines) - pc - 3
        limits = {"jump": (remaining,), "ble": (16, 16, remaining)}.get(op, LIMITS.get(op))
        require(limits is not None and len(tokens) == len(limits), "invalid F4 instruction")
        args = []
        for token, bound in zip(tokens, limits, strict=True):
            require(0 < len(token) <= 8 and token.isdigit() and str(int(token)) == token
                    and int(token) < bound, "invalid F4 operand")
            args.append(int(token))
        code.append((op, *args))
    require(code[-1][0] == "ret", "F4 falls through")
    return code


def interpret(code, x, y):
    """Use a numeric instruction pointer. Encode status and value independently of Lean."""
    regs = [x] + [y] * 15
    pc, flag = 0, False
    while pc < len(code):
        op, *args = code[pc]
        pc += 1
        if op == "ret":
            return 0, regs[args[0]]
        if op in ("trap.overflow", "trap.underflow"):
            if flag:
                return (1 if op == "trap.overflow" else 2), 0
        elif op == "jump":
            pc += args[0]
        elif op == "ble":
            if regs[args[0]] <= regs[args[1]]:
                pc += args[2]
        else:
            d, s = args
            if op == "mov":
                regs[d] = regs[s]
            elif op == "imm":
                regs[d] = s
            elif op == "add":
                total = regs[d] + regs[s]
                flag, regs[d] = total > 255, total & 255
            elif op == "sub":
                flag = regs[d] < regs[s]
                regs[d] = max(0, regs[d] - regs[s])
            else:
                raise ValueError("unknown F4 operation")
    raise ValueError("F4 fell through")


def differential(images, controls, corpus, actual):
    require(len(corpus) == a1.PAIRS * len(images) and set(controls) == {"hoisted", "ordered"},
            "incomplete F4 comparison")
    observed = bytearray()
    for data in (*images.values(), controls["hoisted"], controls["ordered"]):
        code = decode(data)
        for x in range(256):
            for y in range(256):
                observed.extend(interpret(code, x, y))
    require(observed == actual, "F4 instruction execution mismatch")
    normal = actual[:2 * len(corpus)]
    require(not any(normal[::2]), "F4 fault on a total entry")
    a1.compare(images, corpus, normal[1::2])
    expected = bytearray()
    for control in ("hoisted", "ordered"):
        for x in range(256):
            for y in range(256):
                if control == "ordered" and x < y:
                    expected.extend((2, 0))
                elif x + y > 255:
                    expected.extend((1, 0))
                else:
                    expected.extend((0, x+y))
    require(actual[len(normal):] == expected, "F4 guard or first fault changed")


def audit(report, names):
    require(type(report) is dict and set(report) == {"entries", "hoisted"}
            and replay.allowed_axioms(report["hoisted"]) and type(report["entries"]) is list
            and len(report["entries"]) == len(names) > 0, "missing F4 roots")
    for row, name in zip(report["entries"], names, strict=True):
        require(type(row) is dict and set(row) == {"entry", "axioms"} and row["entry"] == name
                and replay.allowed_axioms(row["axioms"]), "invalid F4 entry")


def exercise(compiler, root, work):
    stage, build, isolated, execute = native.lean_tools(compiler, root / "lean", work)
    names = list(a1.requested(native.ROOT))
    packet = native.read_packet(work / "a1.packet", completed=True)
    corpus = storage.read_regular(work / "a1.values", native.MAX_PACKET, "A1 results")
    prior = f1.images(work, names)
    modules = (*a1.CHECKER, *f1.MODULES, *MODULES)
    for name in MODULES[:3]:
        build(name)
    for name in MODULES[3:]:
        stage(name)
    inputs = {f"lean/{m}.lean": (work / f"{m}.lean").read_bytes() for m in modules}
    for path in (*native.DRIVER_INPUTS, "tools/a1.py", "tools/f1.py", "tools/f4.py"):
        inputs[path] = (native.ROOT / path).read_bytes()
    scope = dict(checker=replay.identity(inputs), packet=sha256(packet).hexdigest(),
                 stack=replay.identity(prior), entries=len(names))
    with phase("f4.lower", **scope, pairs=(len(names) + 2) * a1.PAIRS) as detail:
        actual = execute("F4Corpus.lean", cwd=work, limit=(len(names) + 2) * a1.PAIRS * 2)
        images = f1.images(work, names, "F4")
        controls = f1.images(work, ("hoisted", "ordered"), "control")
        differential(images, controls, corpus, actual)
        scope["machine"] = replay.identity(images)
        detail.update(machine=scope["machine"])
    module = "F4Replay.lean"
    with phase("f4.controls", **scope):
        for ext, original, changed in (
                ("f1", prior["credit"], prior["credit"].replace(b"add.checked", b"add.wrap", 1)),
                ("f4", images["credit"], controls["hoisted"]),
                ("f4", images["credit"], images["credit"].replace(b"trap.overflow", b"trap.underflow", 1))):
            require(original != changed, "ineffective F4 control")
            path = work / ("credit." + ext)
            try:
                path.write_bytes(changed)
                a1.replay_packet(work, isolated, module, packet, "F4 chain credit: kernel rejected proof")
            finally:
                path.write_bytes(original)
    with phase("f4.replay", **scope):
        report = a1.replay_packet(work, isolated, module, packet)
        audit(report, names)
    require(f1.images(work, names) == prior and f1.images(work, names, "F4") == images, "F4 image changed")
    for key, raw in inputs.items():
        require(storage.read_regular(native.ROOT / key, len(raw), "F4 checker") == raw, "F4 input changed")
    result = dict(profile=PROFILE, **scope, report=report, corpus=sha256(actual).hexdigest(),
                  artifacts={name: reference("artifact", raw) for name, raw in images.items()})
    print("F4 lowering " + json.dumps(result, sort_keys=True), flush=True)
