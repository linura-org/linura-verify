"""X5. Separate constructor stop, ordered cleanup and abort obligations."""

from tools import a1, fixed_buffer, guard_program, native, partial_buffer as cuts, replay, spec_mutations
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "spec.cleanup"
TOTAL = 1340
EDITS = {
    "debtLast": (b"out.extend(local);\n        out.extend(cut.slots.into_iter().rev());",
                 b"out.extend(cut.slots.into_iter().rev());\n        out.extend(local);"),
    "stagedAsFull": (b"        cut.stop,", b"        if cut.stop == 2 { 3 } else { cut.stop },"),
}


def read(raw, jobs):
    """Keep unknown accounts distinct from two empty event lists."""
    require(type(raw) is bytes and len(raw) <= native.MAX_PACKET, "bad cleanup transcript")
    pos, rows = 0, []
    for job in jobs:
        start = pos
        require(pos + 4 <= len(raw) and raw[pos] <= cuts.FULL and raw[pos+3] <= job.capacity, "bad cleanup cut")
        pos += 4 + raw[pos+3]
        tag = job.exit if job.exit <= cuts.ABORT else cuts.UNKNOWN
        require(pos < len(raw) and raw[pos] == tag, "changed cleanup exit")
        pos += 1
        groups = [raw[start:pos]]
        if tag != cuts.UNKNOWN:
            for _ in range(2):
                require(pos < len(raw) and pos + raw[pos] < len(raw), "truncated cleanup list")
                groups.append(raw[pos+1:pos+1+raw[pos]])
                pos += 1 + raw[pos]
        else:
            groups.extend([b"", b""])
        rows.append(tuple(value.hex() for value in groups))
    require(pos == len(raw), "extra cleanup observation")
    return rows


def compare(want, got):
    def trial(rule):
        return spec_mutations.trial(enumerate(want), got.__getitem__, rule, total=TOTAL)

    exact = trial(lambda a, b: a == b)
    restored = trial(lambda a, b: a[0] == b[0] and a[1] == b[1] and a[2] == b[2])
    require(exact == restored, "cleanup restoration disagrees")
    return dict(exact=exact, restored=restored,
                counts=trial(lambda a, b: a[0] == b[0] and len(a[1]) == len(b[1]) and len(a[2]) == len(b[2])),
                events=trial(lambda a, b: a[1:] == b[1:]),
                no_drops=trial(lambda a, b: a[0] == b[0] and a[2] == b[2]),
                no_debt=trial(lambda a, b: a[:2] == b[:2]))


def amend(row, name):
    stop, pending, _, held = row[:4]
    if name == "stagedAsFull":
        return bytes([cuts.FULL]) + row[1:] if stop == cuts.STAGED else row
    require(name == "debtLast", "unknown cleanup mutation")
    if row[4+held] == cuts.ABORT and pending:
        start = 7 + held
        require(row[start] == pending, "wrong abort order")
        return row[:start] + row[start+1:] + bytes([pending])
    return row


def variants(source, jobs):
    for name, (site, changed) in EDITS.items():
        require(source.count(site) == 1, "changed cleanup observer")
        yield name, source.replace(site, changed), b"".join(amend(job.observe(), name) for job in jobs)


def report(scope, data, outputs):
    jobs = list(guard_program.cases())
    names = ("baseline", *guard_program.SITES, *EDITS)
    require(tuple(outputs) == names and data == b"".join(j.request() for j in jobs), "incomplete cleanup study")
    baseline = read(outputs["baseline"], jobs)
    results = {name: compare(baseline, read(raw, jobs)) for name, raw in outputs.items()}
    for name, count in scope["changed"].items():
        require(results[name]["exact"]["failures"] == count, "changed cleanup correspondence")
    for key, counts in {
        "localFirst": (264, 0, 264, 0, 264),
        "debtLast": (132, 0, 132, 132, 0),
        "stagedAsFull": (450, 450, 0, 450, 450),
        "destroy": (580, 580, 580, 0, 580),
    }.items():
        require(tuple(results[key][name]["failures"] for name in
                      ("exact", "counts", "events", "no_drops", "no_debt")) == counts,
                "changed cleanup sensitivity")
    sources = {name: (native.ROOT / name).read_bytes() for name in
               ("tools/cleanup_adequacy.py", "lean/CleanupAdequacy.lean", "tools/spec_mutations.py")}
    sources.update(data=data, guard=canonical(scope), **outputs)
    return dict(subject=replay.identity(sources), guard=scope["projection"], results=results)


def validate(observed):
    files = fixed_buffer.fixture_sources(cuts.FIXTURE, cuts.IMPORTS)
    subject = fixed_buffer.subject(fixed_buffer.fixture_inputs(cuts.FIXTURE, native.ROOT), files)
    units, trials, scope = guard_program.prepare(files, subject)
    outputs = {k: row[1] for k, row in zip(("baseline", *guard_program.SITES), trials, strict=True)}
    for key, _, output in variants(files["guard.rs"], list(guard_program.cases())):
        outputs[key] = output
    expected = report(scope, units["data"], outputs)
    require(canonical(observed.get(PHASE)) == canonical(expected)
            and canonical(observed.get(guard_program.PHASE)) == canonical(scope), "detached cleanup study")


def exercise(source, scope, units, observed, common, rust, work, stage, execute, run):
    with phase(PHASE) as details:
        outputs = dict(zip(("baseline", *guard_program.SITES), observed, strict=True))
        for key, code, expected in variants(source, list(guard_program.cases())):
            path = rust / "guard.rs"
            path.write_bytes(code)
            lines = units["driver"].decode("ascii").split("\n")
            debug, optimized = a1.rust_outputs(run, rust, lines, len(expected))
            require(debug == optimized == expected and path.read_bytes() == code
                    and (rust / "__driver.rs").read_bytes() == units["driver"]
                    and all((rust / name).read_bytes() == value for name, value in common.items()),
                    "cleanup observation disagreement")
            outputs[key] = debug
        expected = b"".join(outputs[k] for k in ("localFirst", *EDITS))
        module = stage("CleanupAdequacy")
        require(len(expected) <= native.MAX_PACKET and execute(module, cwd=work, limit=len(expected)) == expected
                and (work / module).read_bytes() == (native.ROOT / "lean" / module).read_bytes(),
                "changed cleanup comparison")
        details.update(report(scope, units["data"], outputs))
