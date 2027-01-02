"""F9. Relate the reviewed G2 mix and stencil projections to guarded, interpreted F6 leaves."""

from collections import Counter
from dataclasses import replace
import re

from tools import a1, a4, f5, f6, f6_calling_convention as abi, f6_use as use, gather_numerics as g2
from tools import load_eligibility, native, object_relocation as obj, release_coverage, replay, target_evidence, trust
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "f9.gather"
CHECK = b'"F9/gather"'
DENIED = "F9 composition: kernel rejected proof"
EXTRA = ("Workgroup", "GatherNumerics", "F9", "GatherLaunch")
DRIVERS = ("tools/f9.py", "tools/f6_calling_convention.py", "tools/load_eligibility.py", "tools/target_evidence.py")
BASE = {"wrap": 0x4000, "add": 0x5000}
COUNTS = {0: 16512, 1: 32768, 2: 16256}


PRELUDE = b"#![forbid(unsafe_code)]\n\nuse std::io::{self, Write};\n"


def project(raw):
    """Select the first top-level item after the reviewed crate prelude."""
    require(type(raw) is bytes and 0 < len(raw) <= a4.MAX_CRATE, "invalid G2 source")
    marker = b"fn mix("
    require(raw.count(marker) == 1, "ambiguous G2 function")
    start = raw.index(marker)
    if start:
        prefix = raw[:start]
        require(prefix.startswith(PRELUDE) and
                all(line == b"\n" or re.fullmatch(rb"// [\x20-\x7e]*\n", line)
                    for line in prefix[len(PRELUDE):].splitlines(keepends=True)), "unsupported G2 prelude")
    stop = raw.find(b"\n}\n", start)
    require(start == raw.find(b"fn ") and stop > start and stop + 3 - start <= 4096,
            "unsupported G2 projection")
    return raw[start:stop+3]


def mix(invoke, x, y):
    """None is an unavailable call. A checked overflow still returns the independent residue."""
    require(all(type(v) is int and 0 <= v < 256 for v in (x, y)), "invalid F9 operand")

    def call(site, kind, a, b):
        result = invoke(site, kind, a, b)
        if result is None:
            return None
        require(type(result) is tuple and len(result) == 2 and
                all(type(v) is int and 0 <= v < 256 for v in result) and
                result[1] in ((0,) if kind == "wrap" else (0, 1)), "invalid F9 reply")
        return result

    low = call(0, "wrap", x, x)
    if low is None:
        return None
    wrapped = call(1, "wrap", low[0], y)
    if wrapped is None:
        return None
    twice = call(2, "add", x, x)
    if twice is None:
        return None
    if twice[1]:
        return bytes((1, 0, wrapped[0]))
    total = call(3, "add", twice[0], y)
    if total is None:
        return None
    return bytes((2, 0, wrapped[0])) if total[1] else bytes((0, total[0], wrapped[0]))


def caller(raw):
    """Expose the next contiguous reviewed item. Replay checks both bodies."""
    source = project(raw)
    require(raw.startswith(PRELUDE), "missing F9 caller prelude")
    start = raw.index(source) + len(source)
    marker = b"fn stencil("
    require(raw.count(marker) == 1, "ambiguous F9 caller")
    pos = raw.index(marker)
    stop = raw.find(b"\n}\n", pos)
    require(start <= pos and 0 < stop+3-pos <= 4096 and stop > pos and
            all(line == b"\n" or re.fullmatch(rb"// [\x20-\x7e]*\n", line)
                for line in raw[start:pos].splitlines(keepends=True)), "unsupported F9 caller")
    return raw[pos:stop+3]


def launch(k, events, invoke):
    """Validate G1, then derive peers independently, matching the Rust caller."""
    status, _ = g2.workgroup.reference(k, events)
    data, width, pad = k["input"], k["width"], k["pad"]
    if status != "ok" or pad > 255 or any(x > 255 for x in data):
        return None
    out = bytearray((0, 1))
    for i, x in enumerate(data):
        local = i % width
        peer = i - local if local + 1 == width else i + 1
        right = data[peer] if peer < len(data) else pad
        row = mix(lambda *args: invoke(i, *args), x, right)
        if row is None:
            return None
        if row[0]:
            out[1] = 0
        out.extend(row)
    out.extend(b"\x03\0\0" * (k["capacity"] - len(data)))
    return bytes(out)


def tiled(images, expected):
    ops = {k: f6.decode(images[k]) for k in BASE}
    result = bytearray()
    for name, k, events in g2.trials():
        status, record = g2.answer(k, events)

        def invoke(i, site, entry, x, y):
            require(status == "ok" and i < len(k["input"]), "F9 invalid lane reached")
            return registers(ops[entry], entry, x, y)

        rows = launch(k, events, invoke)
        require(rows == (record if status == "ok" else None), f"F9 launch mismatch at {name}")
        if rows is not None:
            result.extend(rows)
    require(type(expected) is bytes and bytes(result) == expected, "F9 tiled transcript changed")


def late_controls(images, scope):
    # An early arithmetic overflow must not mask a later withheld lane.
    k = g2.workgroup.launch([128, 1, 127], 2, pad=2, spare=1)
    events = g2.workgroup.schedule(k, interleaved=True)
    for mode in (None, "expired", "revoked", "stale"):
        visits = []

        def invoke(i, site, entry, x, y):
            visits.append((i, site))
            flags = {mode: True} if mode and (i, site) == (2, 3) else {}
            return simulate(entry, x, y, images[entry], scope, **flags)

        require(launch(k, events, invoke) == (None if mode else g2.answer(k, events)[1])
                and visits == [(i, s) for i, n in enumerate((3, 4, 4)) for s in range(n)],
                "F9 late withdrawal leaked a partial record")


def registers(ops, entry, x, y):
    result, _ = abi.audit_at(ops, x, y, BASE[entry] + 16)
    require(result == f6.interpret(ops, x, y)[:2], "F9 arithmetic or status mismatch")
    return result


def compare(images, reference):
    """Exhaustive private ABI simulation. Separate controls exercise live relocation."""
    ops = {k: f6.decode(images[k]) for k in BASE}
    counts = Counter()

    def invoke(_, entry, x, y):
        return registers(ops[entry], entry, x, y)

    require(len(reference) == 3*g2.SCALARS, "wrong F9 corpus size")
    for x in range(256):
        for y in range(256):
            result = mix(invoke, x, y)
            offset = 3 * (x*256 + y)
            require(result == reference[offset:offset+3], f"F9 disagreement at {(x, y)}")
            counts[result[0]] += 1
    require(counts == COUNTS, "incomplete F9 status coverage")


def simulate(entry, x, y, image, scope, *, revoked=False, expired=False, stale=False):
    """An atomic diagnostic use. Never execute native image bytes."""
    request = use.Request(entry, BASE[entry], x, y)
    args = dict(checker=scope["checker"], inventory=scope["inventory"])
    key, _, pins = use.review(request, **args)
    linked = obj.link(use.objects(entry, image), entry=entry, load_base=request.base)
    context = dict(target=trust.digest(f6.ABI.encode("ascii")), runtime=scope["checker"],
                   toolchain=scope["toolchain"], policy_epoch=scope["inventory"],
                   source=scope["gather"], revoked=False)
    retained = load_eligibility.observe(linked, **pins, context=context)
    now = context | {"revoked": revoked}
    if stale:
        now["source"] = trust.digest(b"unrelated caller")
    current = load_eligibility.observe(linked, **pins, context=now)
    if not load_eligibility.revalidate(retained, current)["eligible"]:
        return None
    checked = use.Observation(key, 1, 0, 0, 2, 48)
    observation = replace(checked, now=2 if expired else 1)
    result = use.simulate(request, request, checked, observation, linked, **args)
    if result is None:
        return None
    reply = registers(f6.decode(image), entry, x, y)
    require(result == (*reply, 37), "F9 relocated reply changed")
    return reply


def controls(images, scope):
    # At (128,1) the second checked call must not run. Both wraps still run.
    for x, y, sites in ((127, 1, 4), (127, 2, 4), (128, 1, 3)):
        for mode, failed in [(None, -1), *((mode, site) for mode in ("revoked", "expired", "stale")
                                           for site in range(sites))]:
            visits = []

            def invoke(site, entry, a, b):
                visits.append(site)
                flags = {mode: True} if site == failed else {}
                return simulate(entry, a, b, images[entry], scope, **flags)

            result = mix(invoke, x, y)
            require(result == (g2.mix(x, y) if failed < 0 else None)
                    and visits == list(range(sites if failed < 0 else failed+1)), "F9 withdrawal ignored")
    for entry in BASE:
        ops = f6.decode(f6.clobber(images[entry]))
        require(f6.interpret(ops, 128, 128)[:2] == registers(f6.decode(images[entry]), entry, 128, 128),
                "ineffective F9 clobber")
        try:
            registers(ops, entry, 128, 128)
        except abi.SavedByteClobber:
            continue
        raise ValueError("missed F9 saved register violation")


def materials(root):
    inputs = {f"lean/{m}.lean": (root / f"lean/{m}.lean").read_bytes() for m in (*EXTRA, "F9Replay")}
    inputs.update({p: (native.ROOT / p).read_bytes() for p in DRIVERS})
    return inputs


def measurement(root, compiler_revision):
    require(target_evidence.revision_id(compiler_revision), "invalid F9 toolchain")
    gather = g2.sources(root)
    data, counts = g2.corpus()
    observed = g2.measurement(gather, data, counts)
    inputs = materials(root)
    source = project(gather[g2.RUST])
    stencil = caller(gather[g2.RUST])
    reference = data["rust"][:3*g2.SCALARS]
    inventory, _ = release_coverage.inventory()
    inputs.update(mix=source, stencil=stencil, f6=canonical(replay.identity(f6.checker_inputs(root))),
                  gather=canonical(observed), pins=canonical(BASE), request=CHECK, lean=canonical(compiler_revision))
    scope = dict(checker=replay.identity(inputs), inventory=inventory, gather=observed["subject"],
                 toolchain=compiler_revision, source=trust.digest(source), result=trust.digest(reference),
                 caller=trust.digest(stencil), tiled=trust.digest(data["rust"][len(reference):]),
                 launches=counts["ok"], pairs=g2.SCALARS, outcomes=[COUNTS[i] for i in range(3)])
    return scope, source, reference, observed


def exercise(compiler, root, work, stage, build, isolated, parents, images):
    version = native.run_tool([compiler, "--version"], env={"PATH": "/usr/bin:/bin"}, cwd=work, limit=4096)
    revision = re.search(rb"commit ([0-9a-f]{40}),", version)
    require(revision is not None and version.startswith(f"Lean (version {native.lean_pin()[0]}, ".encode("ascii")),
            "missing or unexpected Lean revision")
    scope, source, reference, _ = measurement(root, revision[1].decode("ascii"))
    with phase(PHASE, **scope):
        for module in EXTRA:
            build(module)
        worker = stage("F9Replay")
        path = work / "mix.rs"
        path.write_bytes(source)
        stencil = caller(g2.sources(root)[g2.RUST])
        site = work / "stencil.rs"
        site.write_bytes(stencil)
        require(trust.digest(stencil) == scope["caller"], "changed F9 caller")
        report = a1.replay_packet(work, isolated, worker, CHECK)
        require(type(report) is dict and replay.allowed_axioms(report.get("axioms")) and
                canonical(report) == canonical(dict(root="Replay.gather", sourceBytes=len(source), callerBytes=len(stencil),
                                                     axioms=report["axioms"])), "wrong F9 result")
        for file, original, changed in (
                (path, source, source.replace(b"[2, 0, wrapped]", b"[1, 0, wrapped]")),
                *((site, stencil, changed) for _, changed in g2.mutations(stencil)),
                (work / "add.f5", parents["add"], parents["wrap"]),
                (work / "wrap.x64", images["wrap"], f6.clobber(images["wrap"]))):
            require(file.read_bytes() == original != changed, "ineffective F9 substitution")
            file.write_bytes(changed)
            a1.replay_packet(work, isolated, worker, CHECK, DENIED)
            file.write_bytes(original)
        require(a1.replay_packet(work, isolated, worker, CHECK) == report, "F9 restored replay changed")
        compare(images, reference)
        controls(images, scope)
        tiled(images, g2.corpus()[0]["rust"][len(reference):])
        late_controls(images, scope)
        require(path.read_bytes() == source and site.read_bytes() == stencil, "changed F9 projections")
        require(measurement(native.ROOT, scope["toolchain"])[0] == scope and
                all((work / f"{m}.lean").read_bytes() == (root / f"lean/{m}.lean").read_bytes()
                    for m in (*EXTRA, "F9Replay")), "changed F9 inputs")


def validate(observed):
    scope = observed.get(PHASE)
    require(type(scope) is dict, "missing F9 campaign")
    expected, _, _, upstream = measurement(native.ROOT, scope.get("toolchain"))
    images = {name: f6.lower(f6.leaf(name)) for name in f6.ENTRIES}
    parents = {name: f5.encode(f6.leaf(name)) for name in f6.ENTRIES}
    roots = dict(checker=replay.identity(f6.checker_inputs(native.ROOT)), images=replay.identity(images),
                 parents=replay.identity(parents), abi=f6.ABI, pairs=f6.PAIRS,
                 changed=replay.identity({k: f6.clobber(v) for k, v in images.items()}))
    require(canonical(scope) == canonical(expected) and
            all(canonical(observed.get(name)) == canonical(roots) for name in f6.PHASES) and
            all(canonical(observed.get(name)) == canonical(upstream) for name in g2.PHASES),
            "unbound F9 evidence")
