"""A private x86-64 leaf comparison. Target bytes are data for two interpreters."""

from hashlib import sha256
import json

from tools import a1, f4, f5, native, replay, storage, trust
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

ABI = "F6/x86-64/byte-pair/v1"
ENTRIES = ("add", "sub", "wrap")
MODULES = (*native.MODEL_MODULES, "R0", "SourceUnits", "SourceClaims", "F1", "F1Artifact", "F4", "F4Artifact",
           "F5", "ProofReplay", "F6", "F6Bridge", "F6Use")
DRIVERS = (*native.DRIVER_INPUTS, "tools/a1.py", "tools/f4.py", "tools/f5.py", "tools/f6.py",
           "tools/f6_use.py", "tools/object_relocation.py", "tools/release_coverage.py",
           "tools/verification.py", "tools/trust.py", "tools/evidence.py")
PHASES = ("f6.replay", "f6.compare", "f6.controls")
CHECK, REFUTE = b'"F6/check"', b'"F6/refute"'
PAIRS = len(ENTRIES) * a1.PAIRS
LIMIT = 32


def leaf(name):
    """The F4 rendering must independently match F4.assemble at kernel replay."""
    require(name in ENTRIES, "unknown F6 entry")
    alu = {"add": "add 2 3\ntrap.overflow", "sub": "sub 2 3\ntrap.underflow", "wrap": "add 2 3"}[name]
    return f"F4/v1\nmov 2 0\nmov 3 1\n{alu}\nret 2\n".encode("ascii")


def lower(text):
    """Only these exact register operations and fault paths have a lowering."""
    code = f4.decode(text)
    require(code[:2] == [("mov", 2, 0), ("mov", 3, 1)] and code[-1] == ("ret", 2),
            "unsupported F6 arguments or return")
    middle = code[2:-1]
    add = b"\x00\xc8"
    carry = b"\x0f\x92\xc2"
    if middle == [("add", 2, 3), ("trap.overflow",)]:
        body = add + carry
    elif middle == [("sub", 2, 3), ("trap.underflow",)]:
        body = b"\x28\xc8" + carry + b"\x00\xd2"
    elif middle == [("add", 2, 3)]:
        body = add + b"\xb2\x00"
    else:
        raise ValueError("unsupported F6 arithmetic")
    return b"\x40\x88\xf8\x40\x88\xf1" + body + b"\xb1\x00\xc3"


def clobber(image):
    require(image.endswith(b"\xb1\x00\xc3"), "missing scratch write")
    return image[:-3] + b"\xb3\x00\xc3"


def decode(data):
    """Read the entire fragment through its sole terminal near return."""
    require(type(data) is bytes and 0 < len(data) <= LIMIT, "bad F6 size")
    ops = []
    pos = 0
    while pos < len(data):
        opcode = data[pos]
        pos += 1
        if opcode == 0xC3:
            require(pos == len(data), "trailing F6 bytes")
            return ops
        size = 2 if opcode in (0x40, 0x0F) else 1
        rest = data[pos:pos+size]
        pos += size
        require(len(rest) == size, "truncated F6 instruction")
        op = {(0x40, 0x88, 0xF8): "left", (0x40, 0x88, 0xF1): "right",
              (0x00, 0xC8): "add", (0x28, 0xC8): "sub", (0x00, 0xD2): "double",
              (0x0F, 0x92, 0xC2): "carry", (0xB2, 0): "zero", (0xB1, 0): "scratch",
              (0xB3, 0): "saved"}.get((opcode, *rest))
        require(op is not None, "invalid F6 instruction")
        ops.append(op)
    raise ValueError("missing F6 return")


def interpret(ops, x, y, *, bl=37):
    """Return raw byte lanes even on fault. Never load the target as code."""
    al, cl, dl, cf = 251, 253, 255, 1
    for op in ops:
        if op == "left":
            al = x
        elif op == "right":
            cl = y
        elif op == "add":
            cf, al = divmod(al + cl, 256)
        elif op == "sub":
            cf, al = int(al < cl), (al - cl) & 255
        elif op == "carry":
            dl = cf
        elif op == "double":
            cf, dl = divmod(2 * dl, 256)
        elif op == "zero":
            dl = 0
        elif op == "scratch":
            cl = 0
        elif op == "saved":
            bl = 0
        else:
            raise ValueError("unknown F6 operation")
    return al, dl, bl


def expected_stream(images, *, changed):
    """Reconstruct the complete corpus in F6Corpus order and cross-check F4."""
    require(tuple(images) == ENTRIES, "incomplete F6 comparison")
    expected = bytearray()
    for name in ENTRIES:
        ops, original = decode(images[name]), f4.decode(leaf(name))
        for x in range(256):
            for y in range(256):
                al, dl, bl = interpret(ops, x, y)
                require(f4.interpret(original, x, y) == (dl, al if dl == 0 else 0)
                        and bl == (0 if changed else 37), "F6 result, fault or saved byte differs")
                expected.extend((al, dl, bl))
    return bytes(expected)


def compare(images, actual, *, changed):
    require(len(actual) == 3 * PAIRS, "incomplete F6 comparison")
    require(expected_stream(images, changed=changed) == actual, "F6 model disagreement")


def audit(rows, parents, images, *, changed):
    require(type(rows) is list and len(rows) == len(ENTRIES), "incomplete F6 roots")
    for row, name in zip(rows, ENTRIES, strict=True):
        expected = dict(entry=name, finding="refuted" if changed else "preserved",
                        source=list(parents[name]), image=list(images[name]),
                        sample=[4 if name == "sub" else 8, 0, 0 if changed else 37])
        require(type(row) is dict and replay.allowed_axioms(row.get("axioms"))
                and canonical(row) == canonical(dict(expected, axioms=row["axioms"])), "wrong F6 root")


def validate(observed):
    require(set(PHASES) <= observed.keys(), "missing F6 measurement")
    scope = observed[PHASES[0]]
    keys = ("checker", "parents", "images", "changed")
    require(type(scope) is dict and set(scope) == {*keys, "abi", "pairs"} and scope["abi"] == ABI
            and type(scope["pairs"]) is int and scope["pairs"] == PAIRS
            and all(trust.identity(scope[k]) for k in keys) and scope["images"] != scope["changed"]
            and all(comparable(observed[name]) == comparable(scope) for name in PHASES[1:]),
            "inconsistent F6 measurements")


def checker_inputs(root):
    inputs = {f"lean/{m}.lean": (root / f"lean/{m}.lean").read_bytes()
              for m in (*MODULES, "F6Corpus", "F6Replay")}
    inputs.update({p: (native.ROOT / p).read_bytes() for p in DRIVERS})
    return inputs


def exercise(compiler, root, work):
    work.mkdir()
    stage, build, isolated, execute = native.lean_tools(compiler, root / "lean", work)
    from tools import f6_use, meter_target
    inputs = checker_inputs(root)
    parents = {name: f5.encode(leaf(name)) for name in ENTRIES}
    images = {name: lower(leaf(name)) for name in ENTRIES}
    changed = {name: clobber(image) for name, image in images.items()}
    scope = dict(abi=ABI, checker=replay.identity(inputs), parents=replay.identity(parents),
                 images=replay.identity(images), changed=replay.identity(changed), pairs=PAIRS)

    def verify_files(files, suffix):
        for name, data in files.items():
            require(storage.read_regular(work / (name + suffix), LIMIT, "F6 input") == data, "changed F6 file")

    with phase("f6.replay", **scope):
        for module in MODULES:
            build(module)
        worker, corpus = stage("F6Replay"), stage("F6Corpus")
        for name in ENTRIES:
            (work / f"{name}.f5").write_bytes(parents[name])
            (work / f"{name}.x64").write_bytes(images[name])
        good = a1.replay_packet(work, isolated, worker, CHECK)
        audit(good, parents, images, changed=False)
    with phase("f6.compare", **scope):
        before = execute(corpus, cwd=work, limit=3 * PAIRS)
        compare(images, before, changed=False)
        # Keep the E2 consumer inside the lifetime of these exact positive inputs.
        meter_target.exercise(root, work, stage, build, isolated, parents, images, before)
        verify_files(images, ".x64")
    from tools import f9
    f9.exercise(compiler, root, work, stage, build, isolated, parents, images)
    with phase("f6.controls", **scope):
        windows = f6_use.campaign(images, scope["checker"])
        # Alter the final parent so even a late failure must publish no partial roots.
        old = work / "wrap.f5"
        old.write_bytes(parents["add"])
        a1.replay_packet(work, isolated, worker, CHECK, "F6 chain wrap: kernel rejected proof")
        old.write_bytes(parents["wrap"])
        path = work / "add.x64"
        path.write_bytes(images["add"] + b"\xc3")
        a1.replay_packet(work, isolated, worker, CHECK, "invalid F6 input add")
        for name in ENTRIES:
            (work / f"{name}.x64").write_bytes(changed[name])
        a1.replay_packet(work, isolated, worker, CHECK, "F6 chain add: kernel rejected proof")
        bad = a1.replay_packet(work, isolated, worker, REFUTE)
        audit(bad, parents, changed, changed=True)
        after = execute(corpus, cwd=work, limit=3 * PAIRS)
        compare(changed, after, changed=True)
        require(before[0::3] == after[0::3] and before[1::3] == after[1::3]
                and before[2::3] != after[2::3], "ineffective F6 clobber")
    verify_files(changed, ".x64")
    verify_files(parents, ".f5")
    require(all(storage.read_regular(native.ROOT / key, len(data), "F6 checker") == data
                for key, data in inputs.items()), "F6 checker changed")
    print("F6 windows " + json.dumps(windows, sort_keys=True), flush=True)
    print("F6 leaves " + json.dumps(dict(scope, original=good, substituted=bad,
                                        original_trace=sha256(before).hexdigest(),
                                        changed_trace=sha256(after).hexdigest()), sort_keys=True), flush=True)
