"""By-value C caller for the reviewed Rust buffer. Offline diagnostic only."""

from collections import Counter
from hashlib import sha256
import subprocess

from tools import buffer_source_map, fixed_buffer, native, replay, storage
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

MODEL = (*fixed_buffer.MODEL[:-1], "BufferAbi", "BufferCallback", "BufferAbiTests")
PHASES = ("abi.model", "abi.calls", "abi.controls")
FILES = ("caller.c", "export.rs", "contract.rs")
GUARD_FAULTS = ("duplicate", "spare", "permissive")
REVIEWED = {
    "caller.c": "65e86d93f55585328a1c8e2e5e550272a0560b89589942d80c6592a000c4b751",
    "contract.rs": "17c4521d655c38e5007d0c958aa4c35f5c7481cd477379d563952d3f91428aca",
    "export.rs": "8fe60543032ccb4229fb1af81ced1bf4b734f0ffd0ce17a9bca8bb16b6e3f857",
}
LEVELS = ("0", "3")
# Both tools ship in the exact verified Linux Lean distribution.
PINS = {"clang": "081aec8397d784a522f97e2a962df1c80f1599c6834f7addaa5e0df61fe1e47a",
        "ld.lld": "03c59488d228f2e84daab31232ef159174bc976ae268cfea9887e8fcfcc38c2a"}
TARGET = ("--no-default-config", "--target=" + native.HOST)
CFLAGS = (*TARGET, "-nostdinc", "-std=c17", "-Wall", "-Wextra", "-Werror", "-pedantic-errors")
RUSTFLAGS = ("--edition=2024", "--target", native.HOST, "--crate-type=staticlib",
             "-C", "overflow-checks=yes", "-C", "panic=abort")
LIBS = ("-lm", "-ldl", "-lpthread", "-lgcc_s")


def requests():
    for x in range(256):
        y = (x + 17) % 256
        for n in range(3):
            for tag, operand in ((0, 0), (0, 1), (0, x), (1, x ^ 165), (x, 255)):
                yield bytes((n, x, y, tag, operand))
        for tag in (1, 255):
            yield bytes((x, 201, 202, tag, 0))


def reply(request, *, swap=False, discard=False):
    """Specify only visible bytes. All outcomes have exactly five initialized fields."""
    n, first, second, tag, operand = request
    if swap:
        tag, operand = operand, tag
    if n > 2 or tag > 1:
        return bytes((4 if n > 2 else 5, 0, 0, 0, 0))
    data = bytes((first, second))[:n]
    if tag == 0:
        outcome = (0, data[operand]) if operand < n else (1, 0)
    elif n == 2:
        outcome = (3, 0 if discard else operand)
    else:
        data += bytes([operand])
        outcome = (2, 0)
    return bytes((*outcome, len(data))) + data.ljust(2, b"\0")


def corpus():
    calls = list(requests())
    data = b"".join(calls)
    outputs = {}
    counts = {}
    for label, kwargs in (("normal", {}), ("swapped", dict(swap=True)), ("discarded", dict(discard=True))):
        outputs[label] = b"".join(row + reply(row, **kwargs) for row in calls)
        if kwargs:
            counts[label] = sum(reply(r) != reply(r, **kwargs) for r in calls)
    statuses = Counter(reply(r)[0] for r in calls)
    require(len(calls) == 4352 and set(statuses) == set(range(6)) and all(counts.values())
            and max(map(len, outputs.values())) <= native.MAX_PACKET, "incomplete ABI controls")
    return data, outputs, dict(calls=len(calls), outcomes=[statuses[i] for i in range(6)], **counts)


def guarded_requests():
    for x in range(256):
        y = (x + 17) % 256
        for frame in ((0, y, 99), (1, x, y), (1, 0, y), (2, x, y), (x, 201, 202)):
            for present in (0, 1):
                yield bytes((*frame, x ^ 165, present))


def guarded_reply(request, variant="normal"):
    """Return the committed reply, then the actual callback and nested read."""
    n, a, b, x, present = request
    require(present in (0, 1) and variant in ("normal", "discarded", *GUARD_FAULTS), "unknown callback")
    push = request[:3] + bytes((1, x))
    if n >= 2:
        return reply(push, discard=variant == "discarded") + bytes(11)
    visible = bytes((n, a if n else 0, 0))
    if not present:
        return bytes((6, x)) + visible + bytes(11)
    offered = request[:3] if variant == "spare" else visible
    nested = reply(offered + bytes(2))
    decision = nested[1] if nested[0] == 0 else x
    allow = decision == 0 or (variant == "permissive" and decision != 1)
    result = reply(push) if allow else bytes((7, x)) + visible
    count = 2 if variant == "duplicate" else 1
    return result + bytes((count,)) + offered + bytes((x,)) + nested + bytes((decision,))


def guarded_corpus():
    calls = list(guarded_requests())
    correct = [guarded_reply(row) for row in calls]
    outputs = {"normal": b"".join(row + result for row, result in zip(calls, correct, strict=True))}
    controls = {}
    for label in (*GUARD_FAULTS, "discarded"):
        changed = [guarded_reply(row, label) for row in calls]
        affected = [i for i, out in enumerate(changed) if out != correct[i]]
        require(affected and all((correct[i][:5] != changed[i][:5]) == (label in ("permissive", "discarded"))
                                 for i in affected), "ineffective callback control")
        controls[label] = dict(changed=len(affected), first=affected[0])
        outputs[label] = b"".join(row + result for row, result in zip(calls, changed, strict=True))
    statuses = Counter(row[0] for row in correct)
    observed = [row for row in correct if row[5]]
    require(len(calls) == 2560 and set(statuses) == {2, 3, 4, 6, 7}
            and {row[-1] for row in observed} == set(range(256))
            and all(len(row) == len(calls) * 21 <= native.MAX_PACKET for row in outputs.values()),
            "incomplete callback campaign")
    return b"".join(calls), outputs, dict(
        inputs=len(calls), nested=len(observed), statuses=[statuses[i] for i in range(8)], controls=controls)


def reviewed(inputs):
    # The closed callback symbol and layout are reviewed jointly. Never
    # discover a mismatched declaration by calling through the pointer.
    require({k: sha256(inputs[k]).hexdigest() for k in FILES} == REVIEWED, "unreviewed foreign pair")
    return buffer_source_map.map_source(buffer_source_map.PROFILE, inputs["fixed.rs"])


def guard_mutations(files):
    source = files["contract.rs"]
    site = b"if allow(visible, operand) != 0 {"
    changes = {
        "duplicate": b"allow(visible, operand);\n    " + site,
        "spare": b"if allow(frame, operand) != 0 {",
        "permissive": b"if allow(visible, operand) == 1 {",
    }
    require(tuple(changes) == GUARD_FAULTS, "missing callback control")
    return {key: {"contract.rs": replace(source, site, replacement)} for key, replacement in changes.items()}


def fixture(folder):
    require(folder.resolve() == folder and folder.is_dir()
            and {p.name for p in folder.iterdir()} == set(FILES), "unexpected ABI sources")
    result = {name: storage.read_regular(folder / name, native.MAX_PACKET, name) for name in FILES}
    require(all(0 < len(data) <= native.MAX_PACKET for data in result.values()), "invalid ABI source size")
    return result


def sources(root):
    files = fixture(native.ROOT / "profiles/buffer_abi")
    files["fixed.rs"] = fixed_buffer.sources(native.ROOT / "profiles/buffer")["fixed.rs"]
    files.update({f"lean/{m}.lean": (root / f"lean/{m}.lean").read_bytes() for m in MODEL})
    for path in ("tools/buffer_abi.py", "tools/fixed_buffer.py", "tools/native.py",
                 "tools/buffer_source_map.py", "tools/buffer_program.py", "tools/r0.py"):
        files[path] = (native.ROOT / path).read_bytes()
    return files


def measurement(inputs, data, outputs, counts, guarded=None):
    cases, transcripts, summary = guarded if guarded is not None else guarded_corpus()
    callbacks = dict(summary, source=reviewed(inputs), corpus=sha256(cases).hexdigest(),
                     expected=replay.identity(transcripts))
    flags = canonical([CFLAGS, RUSTFLAGS, LIBS, LEVELS, PINS, native.lean_pin(), native.rust_pin()])
    return dict(subject=replay.identity(dict(inputs, flags=flags)), corpus=sha256(data).hexdigest(),
                expected=replay.identity(outputs), callbacks=callbacks, **counts)


def validate(observed):
    expected = measurement(sources(native.ROOT), *corpus())
    require(all(comparable(observed.get(key)) == comparable(expected) for key in PHASES),
            "missing or changed ABI measurement")


def tools(compiler):
    paths = []
    for name, digest in PINS.items():
        path = compiler.with_name(name)
        raw = storage.read_regular(path, 16 << 20, name)
        require(sha256(raw).hexdigest() == digest, f"unreviewed ABI {name}")
        paths.append(path)
    return paths


def replace(data, original, changed):
    require(data.count(original) == 1, "review ABI control")
    return data.replace(original, changed)


def mutations(files):
    return dict(
        swapped={"caller.c": replace(files["caller.c"], b"v1(frame, tag, operand);", b"v1(frame, operand, tag);")},
        discarded={"contract.rs": replace(files["contract.rs"], b"Err(byte) => (3, byte)", b"Err(_) => (3, 0)")},
        layout={"caller.c": replace(files["caller.c"], b"Byte status, value;", b"Byte value, status;")})


def reject_layout(clang, work, source, *, signature=False):
    """Do not link or execute mismatched declarations."""
    (work / "layout.c").write_bytes(source)
    env = dict(PATH="/usr/bin:/bin", HOME=str(work), TMPDIR=str(work), LANG="C.UTF-8")
    try:
        native.run_tool([clang, *CFLAGS, "-fsyntax-only", "layout.c"], env=env, cwd=work,
                        limit=4096, capture_errors=True)
    except subprocess.CalledProcessError as exc:
        errors = [line for line in exc.output.splitlines() if b"error:" in line]
        if signature:
            expected = ((b"pointer type mismatch", b"Guard", b"unsigned int"),
                        (b"passing 'void *'", b"Guard", b"function pointer"))
        else:
            expected = ((b"static assertion failed", b"reply status"), (b"static assertion failed", b"reply value"))
        require(exc.returncode == 1 and len(errors) == len(expected) and
                all(all(label in line for label in labels) for line, labels in zip(errors, expected, strict=True)),
                "wrong ABI layout rejection")
        return
    raise ValueError("accepted changed ABI layout")


def compare(expected, actual, *, stride=10):
    require(len(actual) == len(expected), "incomplete ABI observations")
    if actual != expected:
        first = next(i for i, (x, y) in enumerate(zip(expected, actual, strict=True)) if x != y)
        raise ValueError(f"ABI mismatch in call {first // stride}, byte {first % stride}")


def check(run, folder, compiler, inputs, expected, callbacks):
    clang, linker = tools(compiler)
    files = {name: inputs[name] for name in (*FILES, "fixed.rs")}
    for level in LEVELS:
        work = folder / level
        work.mkdir(parents=True)
        for name, raw in files.items():
            (work / name).write_bytes(raw)
        run(clang, *CFLAGS, "-O" + level, "-c", "caller.c", "-o", "caller.o", cwd=work)
        run("rustc", *RUSTFLAGS, "-C", "opt-level=" + level, "export.rs", "-o", "libabi.a", cwd=work)
        run(clang, *TARGET, "--ld-path=" + str(linker), "caller.o", "libabi.a",
            *LIBS, "-o", "trial", cwd=work)
        require(all(storage.read_regular(work / name, 1, name) for name in ("caller.o", "libabi.a", "trial")),
                "empty ABI build output")
        require(len(expected) + len(callbacks) <= native.MAX_PACKET, "oversize ABI transcript")
        trial = run(work / "trial", cwd=work, limit=len(expected) + len(callbacks))
        compare(expected, trial[:len(expected)])
        compare(callbacks, trial[len(expected):], stride=21)
        require(all(storage.read_regular(work / k, len(v), k) == v for k, v in files.items()),
                "changed ABI inputs")


def exercise(compiler, root, work, run):
    work.mkdir()
    data, outputs, counts = corpus()
    inputs = sources(root)
    guarded = guarded_corpus()
    cases, callbacks, summary = guarded
    scope = measurement(inputs, data, outputs, counts, guarded)
    stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
    with phase(PHASES[0], **scope):
        for name in MODEL[:-1]:
            build(name)
        path = work / "calls.bin"
        path.write_bytes(data)
        expected = outputs["normal"]
        second = work / "guarded.bin"
        second.write_bytes(cases)
        model = execute(stage(MODEL[-1]), cwd=work, limit=len(expected) + len(callbacks["normal"]))
        compare(expected, model[:len(expected)])
        compare(callbacks["normal"], model[len(expected):], stride=21)
        require(second.read_bytes() == cases, "changed callback corpus")
        require(path.read_bytes() == data and all((work / f"{m}.lean").read_bytes() == inputs[f"lean/{m}.lean"]
                                                  for m in MODEL), "ABI model drift")
    with phase(PHASES[1], **scope):
        check(run, work / "normal", compiler, inputs, outputs["normal"], callbacks["normal"])
    with phase(PHASES[2], **scope):
        variants = mutations(inputs)
        reject_layout(tools(compiler)[0], work, variants["layout"]["caller.c"])
        wrong = replace(inputs["caller.c"], b"typedef Byte (*Guard)", b"typedef unsigned (*Guard)")
        reject_layout(tools(compiler)[0], work, wrong, signature=True)
        for label in ("swapped", "discarded"):
            guarded_output = callbacks["normal"] if label == "swapped" else callbacks[label]
            check(run, work / label, compiler, inputs | variants[label], outputs[label], guarded_output)
        for label, delta in guard_mutations(inputs).items():
            check(run, work / label, compiler, inputs | delta, outputs["normal"], callbacks[label])
        require(inputs == sources(native.ROOT), "changed ABI checkout")
    print(f"Buffer ABI matched {counts['calls']} by-value calls and "
          f"{summary['inputs']} guarded calls with {summary['nested']} nested reads.", flush=True)
