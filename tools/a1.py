"""Offline A1/v1 experiment. Never issue an evidence-v1 or release decision."""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from tools import evidence, native, r0, replay, repository, source_decision, storage
from tools.repository import require
from tools.benchmark import phase

PROFILE = "A1/v1"
LIMIT = 16
PAIRS = 256 * 256
BASE = (*native.MODEL_MODULES, "R0", "SourceUnits", "A1Entries")
CHECKER = (*BASE, "ProofReplay", "SourceClaims", "SourceBridge", "A1Bridge", "A1Replay")


def requested(root):
    """Independent scope. Every extension file and both original units are mandatory."""
    folder = root / "profiles/a1"
    require(folder.resolve() == folder and folder.is_dir(), "missing A1 scope")
    paths = {name: root / "crates" / native.PACKAGE / "src" / f"{name}.rs" for name in native.ENTRIES}
    for path in folder.iterdir():
        name = path.stem
        require(path.name == f"{name}.rs" and path.resolve() == path and path.is_file()
                and len(name) <= 48 and r0.NAME.fullmatch(name) and name not in r0.EXCLUDED_NAMES
                and name not in paths, "invalid or ambiguous A1 unit")
        paths[name] = path
        require(len(paths) <= LIMIT, "excessive A1 scope")
    require(len(paths) > len(native.ENTRIES), "empty A1 extension")
    return dict(sorted(paths.items()))


def inventory(data, sources):
    require(0 < len(data) <= evidence.MAX_RECORD, "A1 inventory size")
    repository.scan_json(data, max_depth=6, max_string=r0.MAX_SOURCE * 2, ascii_only=False)
    spec = repository.parse_json(data.decode("utf-8"), "A1", integer_only=True)
    require(type(spec) is dict and set(spec) == {"profile", "entries"} and spec["profile"] == PROFILE,
            "wrong A1 profile")
    rows = spec["entries"]
    require(type(rows) is list and len(rows) == len(sources) and 0 < len(rows) <= LIMIT, "wrong A1 scope")
    models = {}
    for name, row in zip(sorted(sources), rows, strict=True):
        require(type(row) is dict and set(row) == {"name", "source", "witnesses"}
                and row["name"] == name and type(row["source"]) is str, "wrong A1 entry")
        source_decision.check_witnesses(row["witnesses"])
        data = sources[name]
        rendered = row["source"].encode("utf-8")
        model = r0.Parser(rendered).unit(name)
        require(rendered == data, f"A1 source mismatch for {name}")
        models[name] = dict(parameters=model["parameters"], bindings=model["bindings"],
                            result=model["result"], witnesses=row["witnesses"])
    return models


def plan(models, build, checker):
    """Use the R0 claim graph under a separate, nonportable subject identity."""
    require(build["flags"] == r0.compiler_flags(native.HOST)
            and list(build["mappings"]) == list(models) and models, "A1 configuration mismatch")
    repository.check_profiles(evidence.REGISTRY)
    require(evidence.REGISTRY["revision"] == 2, "unreviewed A1 registry revision")
    target = dict(target=native.HOST)
    claims = list(evidence.obligations(dict(profile="R0", targets=[target])))
    subject = source_decision.ref("request", dict(profile=PROFILE, checker=checker, build=build,
                                  registry=evidence.REGISTRY, models=models, layers=r0.LAYERS))
    roots = {}
    for index, (name, model) in enumerate(models.items()):
        mapping = build["mappings"][name]
        require(mapping["entry"] == name and all(evidence.canonical(mapping[key]) == evidence.canonical(model[key])
                for key in ("parameters", "bindings", "result")), "A1 mapping changed")
        formula = dict(profile=PROFILE, index=index, witnesses=model["witnesses"])
        roots[name] = [source_decision.projection(name, subject, row, formula) for row in claims]
    return dict(subject=subject, roots=roots)


def compare(models, expected, actual):
    size = len(models) * PAIRS
    require(size > 0 and len(expected) == len(actual) == size, "incomplete A1 corpus")
    for i, (want, got) in enumerate(zip(expected, actual, strict=True)):
        if want != got:
            entry, pair = divmod(i, PAIRS)
            x, y = divmod(pair, 256)
            raise ValueError(f"A1 {list(models)[entry]}({x}, {y}) returned {got}, expected {want}")


def rust_corpus(run, work, models, expected, *, imports=()):
    # Only checked identifiers appear in this generated harness. Compile the
    # same staged files as the type checker, one module per source unit.
    lines = ["#![forbid(unsafe_code)]", "use std::io::Write;", *imports]
    for i, name in enumerate(models):
        lines.append(f'#[path = "{name}.rs"] mod unit{i};')
    run_corpus(run, work, models, expected, lines, [f"unit{i}::{name}" for i, name in enumerate(models)])


def run_corpus(run, work, models, expected, lines, symbols):
    lines.append("fn main() { let mut bytes = Vec::new();")
    for symbol in symbols:
        lines.append(f"for x in 0..=255u8 {{ for y in 0..=255u8 {{ bytes.push({symbol}(x, y)); }} }}")
    lines.append("std::io::stdout().write_all(&bytes).unwrap(); }")
    for actual in rust_outputs(run, work, lines, len(models) * PAIRS):
        compare(models, expected, actual)


def rust_outputs(run, work, lines, limit):
    """The same checked-overflow build settings for every reviewed driver."""
    driver = work / "__driver.rs"
    driver.write_text("\n".join(lines), encoding="ascii")
    for opt in ("0", "3"):
        binary = work / f"corpus-{opt}"
        run("rustc", "--edition=2024", "--target", native.HOST, "-C", f"opt-level={opt}",
            "-C", "overflow-checks=yes", driver, "-o", binary, cwd=work)
        yield run(binary, limit=limit, cwd=work)


def produce(compiler, root, out, *, modules=BASE, proofs=("ArithmeticProofs", "A1Proofs"), exporter="A1Export"):
    with TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        stage, build, isolated, _ = native.lean_tools(compiler, root / "lean", work)
        for module in modules:
            build(module)
        for name in (*proofs, "ProofWriter"):
            native.compile_producer(work, name, stage, isolated)
        (work / "proofs.json").touch(exist_ok=False)
        isolated(stage(exporter))
        return native.read_packet(work / "proofs.json")


def check_rows(rows, names):
    require(type(rows) is list and len(rows) == len(names) > 0, "missing A1 findings")
    for i, (row, name) in enumerate(zip(rows, names, strict=True)):
        require(type(row) is dict and set(row) == {"entry", "index", "axioms"} and row["entry"] == name
                and type(row["index"]) is int and row["index"] == i
                and replay.allowed_axioms(row["axioms"]), "wrong A1 proof inventory")


def replay_packet(work, isolated, module, data, rejection=None):
    """A negative control must hit its exact failure and publish no findings."""
    outputs = [work / "checked.json", work / "inventory.json"]
    (work / "proofs.json").write_bytes(data)
    for path in outputs:
        path.write_bytes(b"")
    try:
        isolated(module)
    except subprocess.CalledProcessError as exc:
        error = (exc.output or b"").decode("utf-8", "replace")
        errors = [line for line in error.splitlines() if "error:" in line]
        if (exc.returncode != 1 or not rejection or len(errors) != 1 or not re.fullmatch(
                re.escape(module) + r":\d+:\d+: error: " + re.escape(rejection), errors[0])):
            raise ValueError(f"unexpected {module} replay failure: {error[:1024]!r}") from exc
        require(not any(p.stat().st_size for p in outputs), "rejected terms left output")
        return
    require(rejection is None, "negative control passed")
    require(native.read_packet(outputs[0], completed=True) == data, "changed proof bytes")
    return replay.read_inventory(work)


def consume(work, isolated, packet, models, *, subject=None):
    def attempt(data, rejection=None):
        rows = replay_packet(work, isolated, "A1Replay.lean", data, rejection)
        if rejection is None:
            check_rows(rows, models)
        return rows

    # Exercise the real consumer. Keep all other entries present and unchanged.
    terms = json.loads(packet, object_pairs_hook=repository.unique_object)
    require(type(terms) is list and len(terms) == len(models) > 1, "unexpected A1 terms")

    def encode(items):
        return json.dumps(items, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    attempt(packet + b" ", "noncanonical A1 terms")
    for i, (name, model) in enumerate(models.items()):
        if name in native.ENTRIES:
            continue
        attempt(encode(terms[:i] + terms[i + 1:]), "wrong A1 root count")
        reason = f"A1 {name}: kernel rejected proof"
        # A theorem for a definitionally equal model could be a valid proof.
        # Select a baseline term with a different operator tree.
        other = next(j for j, k in enumerate(models) if k in native.ENTRIES and
                     models[k]["result"] != model["result"])
        attempt(encode([*terms[:i], terms[other], *terms[i + 1:]]), reason)
        path = work / f"{name}.rs"
        source = path.read_bytes()
        x, y = model["parameters"]
        swapped = source.replace(f"({x}: u8, {y}: u8)".encode(), f"({y}: u8, {x}: u8)".encode(), 1)
        require(source != swapped, "unchanged A1 mutation")
        path.write_bytes(swapped)
        try:
            attempt(packet, reason)
        finally:
            path.write_bytes(source)
    with phase("a1.replay", subject=subject, entries=len(models), packet=sha256(packet).hexdigest(),
               proof_bytes=len(packet)):
        return attempt(packet)


def exercise(compiler, root, out, run):
    paths = requested(native.ROOT)
    sources = {name: storage.read_regular(path, r0.MAX_SOURCE, "A1 source") for name, path in paths.items()}
    work = out / "a1"
    work.mkdir()
    stage, build, isolated, execute = native.lean_tools(compiler, root / "lean", work)
    for module in CHECKER[:-1]:
        build(module)
    stage("A1Replay")
    corpus = execute(stage("A1Corpus"), cwd=work, limit=len(paths) * PAIRS)
    raw = storage.read_regular(work / "entries.json", evidence.MAX_RECORD, "A1 inventory")
    models = inventory(raw, sources)
    units = {name: work / f"{name}.rs" for name in models}
    for name, path in units.items():
        path.write_bytes(sources[name])
    version = run("rustc", "-vV", limit=4096).decode("utf-8").strip()
    require(f"host: {native.HOST}" in version.splitlines(), "wrong A1 rustc host")
    info = native.type_units(work, run, version, models, units)
    inputs = {f"lean/{m}.lean": (work / f"{m}.lean").read_bytes() for m in (*CHECKER, "A1Corpus")}
    inputs.update({name: (native.ROOT / name).read_bytes() for name in
                   (*native.DRIVER_INPUTS, *native.SOURCE_CHECKER, "tools/a1.py", "contracts/claims.json")})
    planned = plan(models, info, replay.identity(inputs))
    rust_corpus(run, work, models, corpus)
    subject = planned["subject"]["sha256"]
    with phase("a1.produce", subject=subject, entries=len(models)):
        packet = produce(compiler, root, out)
    rows = consume(work, isolated, packet, models, subject=subject)
    # Exercise the shared source theorem after replay, outside the consumer's imports.
    build("SourceTests")
    print("Source behavior regressions passed (Q03, Q04, Q21).", flush=True)
    from tools import f1

    lowering = f1.exercise(work, stage, build, isolated, execute, models, corpus, packet, rows, subject)
    # Later passes reuse proofs.json. Keep the original terms and Rust-checked corpus for F4.
    (work / "a1.packet").write_bytes(packet)
    (work / "a1.values").write_bytes(corpus)
    require(paths == requested(native.ROOT), "A1 scope changed")
    for name, path in paths.items():
        require(sources[name] == storage.read_regular(units[name], r0.MAX_SOURCE, "staged A1 source")
                == storage.read_regular(path, r0.MAX_SOURCE, "A1 source"), f"A1 source changed: {name}")
    for key, original in inputs.items():
        path = native.ROOT / key
        require(path.is_file() and path.resolve() == path and path.read_bytes() == original,
                f"A1 checker changed: {key}")
    receipt = dict(profile=PROFILE, subject=planned["subject"], graph=source_decision.ref("graph", planned["roots"]),
                   packet=sha256(packet).hexdigest(), corpus=sha256(corpus).hexdigest(), roots=rows)
    print("A1 replay " + json.dumps(receipt, sort_keys=True), flush=True)
    print("F1 replay " + json.dumps(lowering, sort_keys=True), flush=True)
    print(f"A1 checked {len(rows)} entries over {PAIRS} pairs each. Omission, substitution and swap rejected.",
          flush=True)
    from tools import a2

    a2.exercise(compiler, root, out, run, work, packet, models, inputs, version, corpus)
    from tools import h2
    h2.exercise(compiler, root / "lean", work)
