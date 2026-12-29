"""Review harness for the repository-owned A4 crate only."""

from hashlib import sha256

from tools import a1, a4, native, r0, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.repository import require

ROOTS = ("twice", "backward::pair")


def toward(x, y, steps):
    return max(x - steps, min(y, x + steps))


# Independent requirements for each reviewed export. Nothing in the parser
# or the Lean decoder depends on these names, formulas or the graph shape.
SPEC = {
    "forward::shift": lambda x, y: x + int(x < y),
    "backward::shift": lambda x, y: x - int(x > y),
    "toward": lambda x, y: toward(x, y, 1),
    "twice": lambda x, y: toward(x, y, 2),
    "backward::pair": lambda x, y: toward(y, x, 2),
}


def exercise(work, stage, build, isolated, execute, run, parent):
    folder = native.ROOT / "profiles/a4"
    files = a4.read_crate(folder)
    require(set(files) == {"lib.rs", "forward.rs"}, "unreviewed A4 file")
    crate = work / "a4"
    crate.mkdir()
    for name, data in files.items():
        (crate / name).write_bytes(data)
    with phase("a4.extract", entries=len(SPEC)):
        plan = a4.extract(a4.read_crate(crate), ROOTS)
        order = plan["order"]
        require(set(order) == set(SPEC), "unreviewed A4 functions")
        flags = r0.compiler_flags(native.HOST)
        meta = crate / "lib.rmeta"
        run("rustc", *flags, "lib.rs", "-o", meta, cwd=crate)
        require(meta.is_file() and meta.stat().st_size, "missing A4 metadata")
        packet = canonical(plan["program"])
        require(len(packet) <= native.MAX_PACKET, "A4 table size")
        expected = bytes(SPEC[name](x, y) for name in order for x in range(256) for y in range(256))
        a1.run_corpus(run, crate, order, expected,
                      ["#![forbid(unsafe_code)]", "use std::io::Write;", 'include!("lib.rs");'], order)

    for module in ("ModelFixtures", "A4"):
        build(module)
    for module in ("A4Corpus", "A4Replay"):
        stage(module)
    inputs = {f"lean/{m}.lean": (work / f"{m}.lean").read_bytes()
              for m in ("ModelFixtures", "A4", "A4Corpus", "A4Replay")}
    for key in ("tools/a4.py", "tools/a4_checks.py"):
        inputs[key] = (native.ROOT / key).read_bytes()
    checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
    subject = replay.identity(dict(checker=checker.encode("ascii"), graph=canonical(plan), flags=canonical(flags)))
    with phase("a4.replay", entries=len(order), subject=subject):
        (work / "proofs.json").write_bytes(packet)
        actual = execute("A4Corpus.lean", cwd=work, limit=len(expected))
        a1.compare(order, expected, actual)
        path = work / "extracted.ir"
        image = storage.read_regular(path, native.MAX_PACKET, "A4 image")
        require(0 < len(image) <= native.MAX_PACKET, "wrong A4 image size")
        # Keep the image and every other row intact. An in-range substitution
        # must reach the kernel. A forward reference must fail before replay.
        for index, (name, *fields) in enumerate(plan["program"]):
            if len(fields) == 1 and index >= 2:
                edges = fields[0]
                break
        else:
            raise ValueError("no eligible A4 caller")
        for callee, reason in ((index, "A4 invalid table"),
                               ((edges[0][0] + 1) % index, "A4 target: kernel rejected proof")):
            altered = plan["program"].copy()
            altered[index] = [name, [[callee, *edges[0][1:]], *edges[1:]]]
            a1.replay_packet(work, isolated, "A4Replay.lean", canonical(altered), reason)
        renamed = plan["program"].copy()
        renamed[index] = [name + "_other", edges]
        a1.replay_packet(work, isolated, "A4Replay.lean", canonical(renamed), "A4 target: kernel rejected proof")
        report = a1.replay_packet(work, isolated, "A4Replay.lean", packet)
        require(type(report) is dict and set(report) == {"entries", "axioms"}
                and type(report["entries"]) is int and report["entries"] == len(order)
                and replay.allowed_axioms(report["axioms"]), "wrong A4 audit")
    for name, data in inputs.items():
        require(storage.read_regular(native.ROOT / name, len(data), "A4 checker") == data, "changed A4 checker")
    staged = {k: storage.read_regular(crate / k, r0.MAX_SOURCE, "A4 source") for k in files}
    require(staged == files == a4.read_crate(folder) and plan == a4.extract(staged, ROOTS)
            and storage.read_regular(path, len(image), "A4 image") == image, "changed A4 inputs")
    return dict(profile=a4.PROFILE, checker=checker, subject=subject, image=reference("artifact", image),
                report=report, corpus=sha256(actual).hexdigest(), pairs=len(actual), order=order,
                roots=ROOTS, edges=sum(len(f["calls"]) for f in plan["functions"].values()))
