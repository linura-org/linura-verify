"""J13 differential checks on exact I5 descriptors and bounded consumer reads."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a4, a5, closure_checks, evidence, i5, native, object_decoder, reference_checks
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.repository import require


@dataclass(frozen=True)
class Package:
    model: str
    index: bytes
    mappings: tuple
    files: tuple


def capture():
    """The two independent implementations share all but one source file."""
    files = a4.read_crate(native.ROOT / "profiles/relay")
    updated = files | {"correction.rs": files["correction.rs"] + b"\n"}
    model = i5.model()
    mappings = []
    with TemporaryDirectory() as tmp:
        store = Path(tmp)
        for tree in (files, updated):
            key = i5.capture(store, tree)
            desc = i5.descriptor(store, key, model)
            require(desc["sources"] == a5.extract(tree, ["charge::net", "refund::net"])["files"],
                    "unexpected source closure")
            mappings.append((store / key).read_bytes())
    # Aliases may share one mapping. Keep both uses in the edge list.
    before, after = [reference("mapping", raw) for raw in mappings]
    index = canonical(dict(format=object_decoder.FORMAT, mappings=dict(after=after, before=before, copy=before)))
    return Package(model, index, tuple(mappings), tuple(dict.fromkeys((*files.values(), *updated.values()))))


def mutations(package):
    raw = package.mappings[0]
    yield "original", "mapping", raw, package.model
    yield "index", "configuration", package.index, package.model
    yield "wrong-role", "configuration", raw, package.model
    yield "index-as-mapping", "mapping", package.index, package.model
    yield "wrong-model", "mapping", raw, "0" * 64
    yield "opaque", "source", raw, package.model
    yield "empty-source", "source", b"", package.model
    yield "unknown", "unknown", raw, package.model
    for label, changed in (
            ("short", raw[:-1]), ("extra", raw + b"\n"), ("space", raw.replace(b":", b": ", 1)),
            ("bad-header", raw.replace(b"A5/v1", b"A5/v2")), ("image", raw.replace(b"null", b"{}")),
            ("duplicate", raw.replace(b'{"format":', b'{"image":null,"format":')),
            ("duplicate-source", raw.replace(b'"charge.rs"', b'"common.rs"')),
            ("unsorted", raw.replace(b'"charge.rs"', b'"z.rs"')),
            ("escape", raw.replace(b'"lib.rs"', br'"\u006cib.rs"')),
            ("redirect", raw.replace(b'"lib.rs"', b'"../lib.rs"')),
            ("bad-path", raw.replace(b'"charge.rs"', b'"foo//child.rs"')),
            ("unknown-field", raw[:-2] + b',"x":0}\n'), ("binary", raw[:9] + b"\xff" + raw[10:]),
            ("bad-separator", raw.replace(b'},', b'};', 1)),
            ("wrong-role-ref", raw.replace(b'"source"', b'"proof"', 1)),
            ("revision", raw.replace(b'"revision":1', b'"revision":2', 1)),
            ("digest", raw.replace(b'"sha256":"', b'"sha256":"Z', 1)),
            ("leading-zero", raw.replace(b'"bytes":', b'"bytes":0', 1))):
        require(raw != changed, "ineffective decoder control")
        yield label, "mapping", changed, package.model
    source = reference("source", b"x")
    record = dict(format=i5.FORMAT, profile=a5.PROFILE, model=package.model, image=None)
    for count in (0, 1, 4, 5, 32, 33):
        sources = {f"x{i}.rs": source for i in range(count - 1)}
        if count:
            sources["lib.rs"] = source
        if count in (4, 5):
            sources = {key: dict(source, bytes=65536) for key in sources}
        yield f"files-{count}", "mapping", canonical(dict(record, sources=sources)), package.model
    for label, sources in (("absent", {"main.rs": source}), ("zero", {"lib.rs": dict(source, bytes=0)}),
                           ("file-limit", {"lib.rs": dict(source, bytes=65537)}),
                           ("nested", {"a/sub.rs": source, "lib.rs": source})):
        yield label, "mapping", canonical(dict(record, sources=sources)), package.model
    mapping = reference("mapping", raw)
    for width in (1, 128, 129):
        yield f"label-{width}", "configuration", canonical(dict(format=object_decoder.FORMAT,
              mappings={"x" * width: mapping})), package.model
    for size in (1, 9, 10, 999, 1000, 16384, 16385):
        yield f"mapping-{size}", "configuration", canonical(dict(format=object_decoder.FORMAT,
              mappings={"x": dict(mapping, bytes=size)})), package.model
    yield "too-large", "configuration", b"x" * (object_decoder.LIMIT + 1), package.model


def probes(package):
    for name, kind, raw, model in mutations(package):
        try:
            deps = object_decoder.decode(kind, raw, model)
        except ValueError:
            expected = None
        else:
            expected = list(map(reference_checks.literal, deps))
        yield name, dict(kind=kind, raw=raw.decode("latin-1"), model=model), dict(imports=expected)


def variants(direct, package):
    """No answer table for the three concrete roles, even in the omission controls."""
    roots = [(item, [], 0) for item in direct if item[0]["kind"] != "configuration"]
    opaque = {(ref["kind"], raw): [] for (ref, raw), _, _ in roots}
    config, = [item for item in direct if item[0]["kind"] == "configuration"]
    bodies = [(config, 0), *[(closure_checks.binding("mapping", raw), 1) for raw in package.mappings],
              *[(closure_checks.binding("source", raw), 2) for raw in package.files]]
    items = [(obj, object_decoder.decode(obj[0]["kind"], obj[1], package.model), depth) for obj, depth in bodies]
    baseline = roots + items
    answers = opaque | {(ref["kind"], raw): deps for (ref, raw), deps, _ in items}
    index, left, right = items[:3]
    shared = next(ref for ref in left[1] if ref in right[1])
    leaf = next(row for row in items if row[0][0] == shared)

    def replace(item, deps):
        return [(obj, deps if (obj, prior, depth) == item else prior, depth) for obj, prior, depth in baseline]

    yield "complete", baseline, answers, opaque, package.model
    yield "reverse", baseline[::-1], answers, opaque, package.model
    yield "unexpanded", roots + [(config, [], 0)], answers, opaque, package.model
    for name, change in (
            ("omit-shared", replace(left, [ref for ref in left[1] if ref != shared])),
            ("duplicate", replace(right, right[1] + [shared])), ("permuted", replace(left, left[1][::-1])),
            ("deduplicated", replace(index, index[1][:-1])),
            ("missing-source", [row for row in baseline if row != leaf]),
            ("missing-mapping", [row for row in baseline if row != right]),
            ("rank", [(obj, deps, min(level, 1)) for obj, deps, level in baseline]),
            ("disconnected", baseline + [(closure_checks.binding("source", b"extra"), [], 2)])):
        yield name, change, answers, opaque, package.model
    wrong = "0" * 64
    bad = opaque.copy()
    for (ref, raw), _ in bodies:
        try:
            bad[ref["kind"], raw] = object_decoder.decode(ref["kind"], raw, wrong)
        except ValueError:
            require(ref["kind"] == "mapping", "unexpected withheld dependency")
    yield "wrong-model", baseline, bad, opaque, wrong


def certificates(package, objects, trials, checks, store):
    _, (request_id, direct), expected = next(row for row in objects if row[0] == "indexed")
    require(expected is not None, "missing indexed positive control")
    trial = trials[request_id][1]
    packet = checks[trial["recordId"]][1]["packet"]
    records = [reference(k, bytes(data)) for k, data in dict(packet, request=trial["raw"]).items()]
    for name, rows, answers, fallback, model in variants(direct, package):
        data = closure_checks.encode(rows, fallback, store)
        ok = closure_checks.accepts([ref for ref, _ in direct], rows, answers, records)
        yield "decoded-" + name, dict(requestId=request_id, model=list(model.encode("ascii")), **data), (
            expected if ok else None)


def exercise(flags, env, work, run_tool):
    with phase("j13.decoder") as details:
        package = capture()
        cases = list(probes(package))
        raw = canonical([dict(caseId=i, **data) for i, (_, data, _) in enumerate(cases)])
        require(len(raw) <= evidence.MAX_RECORD, "oversized decoder corpus")
        (work / "decodings.json").write_bytes(raw)
        output = run_tool([*flags, "--run", "ObjectDecoderTests.lean"], env=env, cwd=work, limit=evidence.MAX_RECORD)
        require(output.endswith(b"\n"), "unterminated decoder output")
        reference_checks.compare_fields(cases, output.splitlines(), stage="J13")
        details.update(cases=len(cases), rejected=sum(result["imports"] is None for _, _, result in cases),
                       mappings=len(package.mappings), files=len(package.files))
        print(f"J13 matched {len(cases)} object decodings.", flush=True)
        return package, len(raw)


def validate_measurement(observed):
    data = observed.get("j13.decoder", {})
    require(type(data) is dict, "missing J13 decoder measurement")
    cases, rejected = data.get("cases"), data.get("rejected")
    require(type(cases) is int and type(rejected) is int and 0 < rejected < cases
            and type(data.get("mappings")) is int and data["mappings"] == 2 and type(data.get("files")) is int and data["files"] > 2,
            "incomplete J13 decoder comparison")
