"""J12 cold construction. The consumer, never the submitted bytes, selects the obligations."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import body_inventory, buffer_program, buffered_scanner, construction_checks
from tools import evidence, lean_reuse, native, r0, reference_checks, replay, sequence_program
from tools import slice_source, source_decision, storage, verification
from tools.evidence import canonical
from tools.repository import read_json, require

GOALS = ("storage", "decoder", "nested", "filled", "continuations")
ENTRY = b"#![forbid(unsafe_code)]\npub mod fixed;\npub mod field;\npub mod sequence;\npub mod input;\n"
CHECKER = (
    "cold", "cold_selection", "lean_reuse", "construction_checks", "reference_checks", "identity_checks",
    "evidence", "r0", "source_decision", "native", "verification", "repository", "storage", "replay",
    "a4", "body_inventory", "buffer_program", "buffered_scanner", "slice_source", "sequence_program",
)


def _snapshot(root, names):
    """Snapshot only reviewed, bounded, regular consumer files."""
    result = {}
    for name in names:
        limit = r0.MAX_SOURCE if name.endswith(".rs") else evidence.MAX_RECORD
        if name == "contracts/source-cases.json":
            limit = 4096  # Preserve source_decision.case_bytes before staging.
        content = storage.read_regular(root / name, limit, "J12 consumer file")
        require(0 < len(content) <= limit, "invalid J12 input size")
        result[name] = content
    return result


def inputs(root):
    return _snapshot(root, native.J12_CONSUMER_INPUTS)


def selection(files):
    field, scanner, buffer, client = (files[name] for name in native.J12_RUST)
    decoder = slice_source.Extractor(field, slice_source.FIELD)
    term = dict(decoder=decoder.extract(), scanner=sequence_program.Parser(scanner).extract(),
                buffer=buffer_program.Parser(buffer).extract(), published=buffered_scanner.project(client),
                goals=GOALS)
    return term, dict(decoder_operations=decoder.operations, decoder_bindings=list(decoder.locals))


def contract(files):
    term, uses = selection(files)
    sources = body_inventory.source_manifest({name: files[name] for name in native.J12_RUST})
    proof = {name: sha256(value).hexdigest() for name, value in files.items() if name.endswith(".lean")}
    # The cold run also depends on the code disabling diagnostic object
    # restoration. Bind its exact bytes without staging executable inputs.
    driver = _snapshot(native.ROOT, (f"tools/{name}.py" for name in CHECKER))
    driver["lib.rs"] = ENTRY
    return dict(sources=sources, bindings=uses, selected=term,
                target=native.HOST, rust=native.rust_pin(), flags=r0.compiler_flags(native.HOST),
                lean=native.lean_pin(), proof=proof, axioms=["propext"], checker=replay.identity(driver),
                assumes=["reviewed-extraction", "safe-slice-library", "module-resolution", "compiler",
                         "host", "allocation-and-stack", "adequate-resources"])


def check_r0(root, files, plans):
    """Tie both actual plan entries to the fixed source, mapping and functional contract."""
    verification.validate_snapshot(dict(format=verification.FORMAT, operation="plan", plans=plans))
    models = r0.checked_models(read_json(root / "contracts/arithmetic-v1.json", integer_only=True),
                               native.ENTRIES)
    cases = source_decision.cases(root / "contracts/source-cases.json", native.ENTRIES)
    for entry in native.ENTRIES:
        raw = files[f"crates/{native.PACKAGE}/src/{entry}.rs"]
        model = models[entry]
        request = plans[entry]["request"]
        mapping = r0.check_source(raw, entry, model)
        formula = dict(profile="arithmetic/v1", spec="Fixtures." + entry,
                       witnesses=model["witnesses"], cases=cases[entry])
        require(request["source"] == evidence.reference("source", raw)
                and request["mapping"] == source_decision.ref("mapping", mapping)
                and request["model"] == source_decision.ref("model", model)
                and request["contract"] == source_decision.ref("contract", formula),
                "detached J12 arithmetic contract")


def plan(root, plans):
    files = inputs(root)
    check_r0(root, files, plans)
    return dict(format="linura-verify.j12-experiment/v1", plan=verification._plan_id(plans),
                inputs=replay.identity(files), scanner=contract(files))


def inspect(path):
    raw = storage.read_regular(Path(path).absolute(), evidence.MAX_RECORD, "reviewed J12 selection")
    require(0 < len(raw) <= evidence.MAX_RECORD, "invalid J12 selection size")
    return raw


def require_selection(expected, actual):
    # Compare canonical bytes, including every dependency. Do not deserialize
    # a candidate as paths, compiler options, proof names or a weaker plan.
    require(type(expected) is bytes, "missing J12 selection")
    native.check_expected_plan(actual, expected)


def arithmetic_cases(plans):
    rows = list(construction_checks.examples(plans, reference_checks.request_intent))
    # A syntactically valid reference to an earlier request is not a
    # digest answer for this exact frame. Reject for that reason alone.
    for name, item, _ in rows[:]:
        if name in native.ENTRIES:
            frame = item["frame"].copy()
            frame[-1] ^= 1
            rows.append((name + "-stale-frame", dict(item, frame=frame), dict(projection=None)))
    require(len(rows) == 36 and sum(r["projection"] is None for _, _, r in rows) == 26,
            "incomplete cold construction trials")
    return rows


def scanner_cases(files, term):
    yield term, True
    for i in range(len(GOALS)):
        yield term | {"goals": GOALS[:i] + GOALS[i+1:]}, False
    yield term | {"goals": GOALS[::-1]}, False
    yield term | {"goals": GOALS + GOALS[:1]}, False
    # Re-extract changed Rust rather than setting a flag on the expected outcome.
    for path, before, after in (
        ("profiles/parser/field.rs", b"from_le_bytes", b"from_be_bytes"),
        ("profiles/parser/sequence.rs", b"base + 2", b"base + 1"),
        ("profiles/buffer/fixed.rs", b"..self.len]", b"..N]"),
        ("profiles/buffered/input.rs", b"_buffer.as_slice()", b"_batch"),
    ):
        source = files[path]
        require(source.count(before) == 1, "review scanner substitution")
        changed, _ = selection(files | {path: source.replace(before, after)})
        require(changed != term, "ineffective scanner substitution")
        yield changed, False


def compile_rust(work, files, statement):
    rust = native.rust_tools(native.rust_pin(), compiler_only=True)
    env = dict(PATH=f"{rust}:/usr/bin:/bin", HOME=str(work), TMPDIR=str(work), LANG="C.UTF-8")
    native.check_version("rustc", f"rustc {native.rust_pin()} ", env, work)
    crate = {Path(name).name: files[name] for name in native.J12_RUST}
    crate["lib.rs"] = ENTRY
    for name, data in crate.items():
        (work / name).write_bytes(data)
    native.run_tool(["rustc", *statement["flags"], "lib.rs", "-o", "checked.rmeta"], env=env, cwd=work)
    require((work / "checked.rmeta").stat().st_size and
            all((work / name).read_bytes() == data for name, data in crate.items()),
            "changed J12 Rust inputs")


def execute(compiler, root, work, modules, filename, data, files, *, args=()):
    require(0 < len(data) <= evidence.MAX_RECORD, "oversized J12 transport")
    work.mkdir()
    path = work / filename
    path.write_bytes(data)
    stage, build, _, run = native.lean_tools(compiler, root / "lean", work)

    def verify():
        require(path.read_bytes() == data and all(
            (work / (name + ".lean")).read_bytes() == files["lean/" + name + ".lean"]
            for name in modules), "changed J12 proof or transport")

    # A cold consumer never imports an earlier checkout's compiled diagnostics.
    with lean_reuse.activate(None):
        for name in modules[:-1]:
            build(name)
        main = stage(modules[-1])
        verify()
        output = run(main, cwd=work, limit=evidence.MAX_RECORD, args=args)
        verify()
        return output


def scope(plan_id, source):
    return dict(plan=plan_id, entries=len(native.ENTRIES), cases=36, withheld=26,
                scanner=sha256(canonical(source)).hexdigest(), scanner_cases=12, rejected=11,
                goals=len(GOALS))


def consume(root, plans, expected):
    """Run after staging. Agreement authorizes no R0 or scanner admission."""
    actual = plan(root, plans)
    require_selection(expected, actual)
    files = inputs(root)
    require(replay.identity(files) == actual["inputs"], "changed consumer snapshot")
    rows = arithmetic_cases(plans)
    request = canonical([dict(caseId=i, **item) for i, (_, item, _) in enumerate(rows)])
    items, accepted = zip(*scanner_cases(files, actual["scanner"]["selected"]))
    require(len(items) == 12 and sum(accepted) == 1, "incomplete cold scanner trials")
    with TemporaryDirectory(dir=root) as runtime:
        runtime = Path(runtime)
        compile_rust(runtime, files, actual["scanner"])
        version, digest, archive = native.lean_pin()
        compiler = native.extract_lean(runtime, version, digest, archive, consumer=True)
        native.check_version(compiler, f"Lean (version {version},", {"PATH": "/usr/bin:/bin"}, runtime)
        result = execute(compiler, root, runtime / "arithmetic", native.J12_LEAN_MODULES,
                         "projections.json", request, files)
        require(result.endswith(b"\n"), "unterminated J12 consumer output")
        reference_checks.compare_fields(rows, result.splitlines(), stage="J12 cold consumer")
        output = execute(compiler, root, runtime / "scanner", native.J12_SCANNER,
                         "selection.json", canonical(items), files, args=("selection",))
        require(output == canonical(accepted), "wrong J12 scanner obligations")
    require_selection(expected, plan(root, plans))
    require(inputs(native.ROOT) == files, "changed J12 checkout inputs")
    return scope(actual["plan"], actual["scanner"])
