"""Build the arithmetic fixtures and replay their Lean proofs. Only the explicit bootstrap command may download tools."""

from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import replay, repository, storage  # noqa: E402

HOST = "x86_64-unknown-linux-gnu"
CORPUS_BYTES = 2 * 256 * 256
PACKAGE = "arithmetic-fixtures"
MAX_ARCHIVE = 1024 * 1024 * 1024
MAX_PACKET = 1024 * 1024
MODEL_MODULES = ("M0", "M0Claims", "Arithmetic", "ArithmeticModels", "ProofData")
DRIVER_INPUTS = ("tools/native.py", "tools/repository.py", "tools/isolate.py", "tools/replay.py", "tools/storage.py",
                 "lean-toolchain", "tools/lean-linux.sha256")
CONSUMER = (*MODEL_MODULES, "ProofReplay", "CheckPacket")
SOURCE_MODULES = ("ModelFixtures", "R0", "SourceUnits", "SourceClaims", "SourceBridge", "SourceReplay")
ENTRIES = ("credit", "remaining")
SOURCE_CHECKER = ("tools/trust_paths.py", "tools/incremental.py",
                  "tools/trust.py", "tools/verify.py", "tools/verification.py", "tools/source_decision.py",
                  "tools/evidence.py", "tools/r0.py", "contracts/evidence-v1.schema.json", "rust-toolchain.toml")
SOURCE_CONTRACTS = ("arithmetic-v1.json", "source-cases.json")
SOURCE_INPUTS = (*SOURCE_CHECKER, "contracts/claims.json", *(f"contracts/{name}" for name in SOURCE_CONTRACTS),
                 *(f"lean/{m}.lean" for m in SOURCE_MODULES),
                 *(f"crates/{PACKAGE}/src/{entry}.rs" for entry in ENTRIES))
CONSUMER_INPUTS = (*DRIVER_INPUTS, *SOURCE_INPUTS, *(f"lean/{m}.lean" for m in CONSUMER))
PACKET = ROOT / "target" / "m0-proof-terms.json"


class MissingPrerequisite(ValueError):
    """Offline tools or materials are unavailable."""


class PlanMismatch(ValueError):
    """The current requests differ from the consumer's expectation."""


def check_expected_plan(plans, expected):
    if expected is not None:
        from tools.evidence import canonical
        if canonical(plans) != expected:
            raise PlanMismatch("the reviewed plan has changed")


def lean_pin():
    lean = re.fullmatch(r"leanprover/lean4:v(\d+\.\d+\.\d+)\n",
                        (ROOT / "lean-toolchain").read_text(encoding="ascii"))
    if not lean:
        raise ValueError("Expected an exact Lean release")
    digest, archive = (ROOT / "tools/lean-linux.sha256").read_text(encoding="ascii").split()
    if not re.fullmatch("[a-f0-9]{64}", digest) or archive != f"lean-{lean[1]}-linux.tar.zst":
        raise ValueError("Lean archive pin does not match lean-toolchain")
    return lean[1], digest, archive


def rust_pin():
    manifest = (ROOT / "rust-toolchain.toml").read_text(encoding="ascii")
    rust = re.fullmatch(r'\[toolchain\]\nchannel = "(\d+\.\d+\.\d+)"\nprofile = "minimal"\n'
                        r'components = \["clippy", "rustfmt"\]\n', manifest)
    if not rust:
        raise ValueError("Expected an exact Rust release")
    return rust[1]


def archive_path(archive):
    return Path.home() / ".cache" / "linura-verify" / archive


def verify_archive(path, digest, copy=None):
    """Hash the exact stream staged for extraction, including on a warm cache."""
    if path.is_symlink() or not path.is_file():
        raise MissingPrerequisite(f"Missing regular archive {path}. Run make bootstrap.")
    checksum = sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            if size > MAX_ARCHIVE:
                raise ValueError("Lean archive exceeds the download limit")
            checksum.update(block)
            if copy is not None:
                copy.write(block)
    if checksum.hexdigest() != digest:
        raise ValueError(f"Lean archive checksum mismatch at {path}. Move it aside and run make bootstrap.")


def bootstrap():
    rust = rust_pin()
    lean, digest, archive = lean_pin()
    subprocess.run(["rustup", "toolchain", "install", f"{rust}-{HOST}", "--profile", "minimal",
                    "--component", "clippy,rustfmt", "--no-self-update"], check=True, timeout=600)
    dest = archive_path(archive)
    if dest.exists() or dest.is_symlink():
        verify_archive(dest, digest)
        print(f"Verified cached archive {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        url = f"https://github.com/leanprover/lean4/releases/download/v{lean}/{archive}"
        subprocess.run(["curl", "-q", "--proto", "=https", "-fsSL", "--retry", "3",
                        "--max-filesize", str(MAX_ARCHIVE), "--connect-timeout", "30",
                        "--output", archive, url], cwd=tmp, check=True, timeout=600)
        download = Path(tmp) / archive
        verify_archive(download, digest)
        download.replace(dest)


def extract_lean(out, lean, digest, archive):
    staged = out / archive
    with staged.open("xb") as copy:
        verify_archive(archive_path(archive), digest, copy)
    subprocess.run(["tar", "--zstd", "-xf", archive, "--no-same-owner"], cwd=out,
                   env={"PATH": "/usr/bin:/bin"}, check=True, timeout=180, stdout=2)
    staged.unlink()
    return out / f"lean-{lean}-linux" / "bin" / "lean"


def rust_tools(rust, *, compiler_only=False):
    toolchain = f"{rust}-{HOST}"
    if not shutil.which("rustup"):
        raise MissingPrerequisite("Missing rustup. Install rustup and run make bootstrap first.")
    env = dict(os.environ, RUSTUP_AUTO_INSTALL="0")
    installed = subprocess.check_output(["rustup", "toolchain", "list"], text=True, cwd="/",
                                        env=env, timeout=30)
    if toolchain not in {line.split()[0] for line in installed.splitlines() if line.strip()}:
        raise MissingPrerequisite(f"Missing {toolchain}. Run make bootstrap first.")
    rustc = subprocess.check_output(["rustup", "which", "--toolchain", toolchain, "rustc"],
                                    text=True, cwd="/", env=env, timeout=30).strip()
    rust_bin = Path(rustc).parent
    tools = ("rustc",) if compiler_only else (
        "cargo", "rustc", "rustfmt", "cargo-fmt", "cargo-clippy", "clippy-driver")
    for tool in tools:
        if not (rust_bin / tool).is_file() or not os.access(rust_bin / tool, os.X_OK):
            raise MissingPrerequisite(f"Missing {tool} in {toolchain}. Run make bootstrap first.")
    return rust_bin


def read_unit(path):
    from tools.r0 import MAX_SOURCE, SourceError

    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE + 1)
    if len(data) > MAX_SOURCE:
        raise SourceError("source size limit", MAX_SOURCE, kind="INCONCLUSIVE", entry=path.stem)
    return data


def source_bytes(path):
    if path.suffix == ".rs":
        return read_unit(path)
    if path.name == "source-cases.json":
        from tools.source_decision import case_bytes
        return case_bytes(path)
    return path.read_bytes()


def copy_inputs(root, paths):
    for relative in paths:
        source = ROOT / relative
        if source.resolve() != source or not source.is_file():
            raise ValueError(f"Expected a regular source file: {relative}")
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if Path(relative).as_posix() in SOURCE_INPUTS:
            target.write_bytes(source_bytes(source))
        else:
            shutil.copyfile(source, target)


def check_snapshot(root, paths):
    """Withhold the source report if checkout inputs drift during the run."""
    for name in paths:
        current, staged = ROOT / name, root / name
        if not current.is_file() or current.resolve() != current:
            raise ValueError(f"R0 input moved: {name}")
        data = source_bytes(current)
        repository.require(data == staged.read_bytes(), f"R0 input changed: {name}")


def stage_sources(out):
    """Keep Cargo away from the checkout's ancestor config and local build products."""
    root = out / "source"
    for parent in (ROOT, *root.parents):
        for name in ("config", "config.toml"):
            config = parent / ".cargo" / name
            if config.exists() or config.is_symlink():
                raise ValueError(f"Unreviewed Cargo configuration: {config}")
    fixture = Path("contracts/arithmetic-v1.json")
    paths = [Path("Cargo.toml"), Path("Cargo.lock"), fixture]
    for folder in ("crates", "lean"):
        paths.extend(path.relative_to(ROOT) for path in (ROOT / folder).rglob("*")
                     if path.suffix in {".rs", ".toml", ".lean"})
    copy_inputs(root, sorted(paths))
    # Check the actual staged bytes before JSON decoding can normalize keys or numbers.
    repository.read_json(root / fixture, integer_only=True)
    return root


def check_units(root, run, rust):
    from tools.r0 import checked_models

    contract = repository.read_json(root / "contracts/arithmetic-v1.json", integer_only=True)
    models = checked_models(contract, ENTRIES)
    return type_units(root, run, rust, models, {name: root / "crates" / PACKAGE / "src" / f"{name}.rs"
                                               for name in ENTRIES})


def type_units(root, run, rust, models, paths):
    from tools.r0 import SourceError, check_source, compiler_flags

    flags = compiler_flags(HOST)
    mappings = {}
    for entry, unit in paths.items():
        data = read_unit(unit)
        try:
            mappings[entry] = check_source(data, entry, models[entry])
        except SourceError as exc:
            exc.entry = entry
            raise
        metadata = root / f"{entry}.rmeta"
        repository.require(not metadata.exists() and not metadata.is_symlink(), "stale R0 metadata")
        run("rustc", *flags, unit, "-o", metadata)
        repository.require(metadata.is_file() and not metadata.is_symlink() and metadata.stat().st_size > 0,
                           "missing R0 metadata")
        repository.require(read_unit(unit) == data, "R0 source changed during type checking")
    return dict(rust=rust, flags=flags, mappings=mappings)


def model_policy(root, modules):
    inputs = {name: (root / name).read_bytes() for name in DRIVER_INPUTS}
    inputs.update({m: (modules / f"{m}.lean").read_bytes() for m in CONSUMER})
    return replay.identity(inputs)


def source_inputs(root, modules, fixtures, units, policy, build):
    inputs = {name: (modules / f"{name}.lean").read_bytes() for name in SOURCE_MODULES}
    inputs.update({name: (root / name).read_bytes() for name in (*SOURCE_CHECKER, "contracts/claims.json")})
    for name in SOURCE_CONTRACTS:
        inputs[name] = source_bytes(fixtures / name)
    inputs["M0"] = policy.encode("ascii")
    inputs["build"] = json.dumps(build, sort_keys=True, separators=(",", ":")).encode("ascii")
    for entry in ENTRIES:
        data = read_unit(units / f"{entry}.rs")
        repository.require(sha256(data).hexdigest() == build["mappings"][entry]["source"],
                           "R0 source differs from rustc input")
        inputs[f"{entry}.rs"] = data
    return inputs


def source_identity(root, modules, fixtures, units, policy, build):
    return replay.identity(source_inputs(root, modules, fixtures, units, policy, build))


def source_checker(root, policy):
    return replay.identity({name: (root / name).read_bytes() for name in
                            (*SOURCE_CHECKER, *(f"lean/{m}.lean" for m in SOURCE_MODULES))}
                           | {"M0": policy.encode("ascii")})


def source_report(work, packet, policy, build):
    """Bind complete, ordered kernel findings to the exact source and compiler inputs."""
    return bind_source_rows(work, packet, policy, build, replay.read_inventory(work))


def bind_source_rows(work, packet, policy, build, rows):
    from tools import source_decision

    repository.require(type(rows) is list and len(rows) == len(ENTRIES), "incomplete R0 inventory")
    clauses = source_decision.cases(work / "source-cases.json", ENTRIES)
    for entry, row in zip(ENTRIES, rows):
        source_decision.check_root(row, entry, clauses[entry])
    subject = source_identity(ROOT, work, work, work, policy, build)
    return dict(scope="R0", subject=subject, packet=sha256(packet).hexdigest(),
                roots=rows, build=build)


def check_corpus(name, data):
    from examples import check_design

    if len(data) != CORPUS_BYTES:
        raise ValueError(f"{name} returned {len(data)} bytes, expected {CORPUS_BYTES}")
    for i, value in enumerate(data):
        pair, operation = divmod(i, 2)
        a, b = divmod(pair, 256)
        oracle = (check_design.credit, check_design.remaining)[operation]
        expected = oracle(a, b)
        if value != expected:
            raise ValueError(f"{name} {oracle.__name__}({a}, {b}) returned {value}, expected {expected}")
    print(f"{name} matched 65536 pairs per function. SHA-256 {sha256(data).hexdigest()}", flush=True)


def check_workspace(metadata, root):
    packages = metadata["packages"]
    if len(packages) != 1:
        raise ValueError("Unexpected workspace packages")
    package = packages[0]
    crate = root / "crates" / PACKAGE
    if (package["name"] != PACKAGE or package["source"] is not None or package["dependencies"]
            or package["edition"] != "2024" or package["publish"] != []
            or Path(package["manifest_path"]) != crate / "Cargo.toml"
            or len(package["targets"]) != 1):
        raise ValueError("Unexpected workspace inputs. Review dependencies and build targets.")
    target = package["targets"][0]
    if (target["kind"] != ["bin"] or target["name"] != PACKAGE or target["test"] is not True
            or target["edition"] != "2024" or target.get("required-features")
            or Path(target["src_path"]) != crate / "src/main.rs"):
        raise ValueError("Unexpected fixture entry point or disabled tests")


def run_tool(args, *, env, cwd, limit=None, timeout=120, capture_errors=False):
    """Drain binary stdout under a single deadline and stop the process group on failure."""
    print("+", *args, flush=True, file=sys.stderr)
    deadline = monotonic() + timeout
    output = bytearray()
    with subprocess.Popen(args, cwd=cwd, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                          stderr=subprocess.STDOUT if capture_errors else None,
                          stdout=subprocess.PIPE if limit is not None else 2) as process:
        try:
            if process.stdout is not None:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while True:
                        left = deadline - monotonic()
                        if left <= 0 or not selector.select(left):
                            raise subprocess.TimeoutExpired(args, timeout)
                        block = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(output)))
                        if not block:
                            break
                        if len(output) + len(block) > limit:
                            raise ValueError(f"{args[0]} exceeded {limit} output bytes")
                        output.extend(block)
            status = process.wait(timeout=max(0, deadline - monotonic()))
            if status:
                raise subprocess.CalledProcessError(status, args, output=bytes(output))
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
    return bytes(output)


def read_packet(path, *, completed=False):
    """Limit the bytes actually read, including when a cached file changes."""
    if not path.exists() and not path.is_symlink():
        if completed:
            raise ValueError("Consumer did not produce a complete replay output")
        raise MissingPrerequisite("Expected a regular M0 packet. Run make proofs first.")
    data = storage.read_regular(path, MAX_PACKET, "M0 packet")
    if completed and not data:
        raise ValueError("Consumer did not produce a complete replay output")
    if not data or len(data) > MAX_PACKET:
        raise ValueError("Empty or oversized M0 proof packet")
    if not completed:
        data.decode("utf-8", errors="strict")
        repository.scan_json(data, max_depth=16, max_string=1024, ascii_only=False, max_digits=78)
    return data


def publish_packet(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if (path.parent.resolve() != path.parent or path.is_symlink()
            or (path.exists() and not path.is_file())):
        raise ValueError("Refusing a redirected M0 packet path")
    storage.publish(path, data, replace=True)
    print(f"Wrote {len(data)} proof bytes to {path}", flush=True)


def lean_tools(compiler, source, work):
    env = {"PATH": "/usr/bin:/bin", "LEAN_PATH": str(work), "TMPDIR": str(work),
           "HOME": str(work), "LANG": "C.UTF-8"}
    flags = [compiler, "-DwarningAsError=true"]

    def stage(module):
        path = source / f"{module}.lean"
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Expected a regular Lean source: {path}")
        shutil.copyfile(path, work / path.name)
        return path.name

    def build(module):
        run_tool([*flags, "-o", f"{module}.olean", stage(module)], env=env, cwd=work)

    def isolated(module, *, timeout=120):
        run_tool([sys.executable, "-I", "-B", ROOT / "tools/isolate.py", compiler, module],
                 env=env, cwd=work, limit=65536, capture_errors=True, timeout=timeout)

    def execute(module, *, cwd=source, limit=None):
        return run_tool([*flags, "--run", module], env=env, cwd=cwd, limit=limit)

    return stage, build, isolated, execute


def compile_producer(work, name, stage, isolated):
    # No unrestricted process imports producer declarations, even during tests.
    compiled = work / "compiled"
    compiled.mkdir()
    try:
        isolated(stage(name))
    except subprocess.CalledProcessError as exc:
        diagnostic = (exc.output or b"").decode("utf-8", "replace").splitlines()
        reason = next((s for s in diagnostic if "error" in s.lower()), "producer did not complete")
        raise ValueError(f"isolated proof compilation failed: {reason[:240]!r}") from exc
    module = compiled / f"{name}.olean"
    repository.require(list(compiled.iterdir()) == [module] and module.is_file() and not module.is_symlink()
                       and 0 < module.stat().st_size <= MAX_PACKET, "unexpected producer output")
    module.rename(work / module.name)
    compiled.rmdir()


def lean_phase(compiler, source, work, *, packet=None, tests=False, bridges=None, experiment=False):
    """Only the approved modules and the term packet enter the consumer."""
    stage, build, isolated, execute = lean_tools(compiler, source, work)

    def checked(module, entries=()):
        for name in ("checked.json", "inventory.json"):
            (work / name).write_bytes(b"")
        if module == "SourceReplay":
            (work / "selection.json").write_text(json.dumps([f"{e}.rs" for e in entries]), encoding="ascii")
        try:
            isolated(module + ".lean")
        except subprocess.CalledProcessError as exc:
            if module != "SourceReplay":
                raise
            # Surface compiler diagnostics for the reviewed entry point only.
            failures = (exc.output or b"").decode("utf-8", "replace").splitlines()
            reason = next((line for line in failures if line.startswith("SourceReplay.lean:")
                           and "error:" in line), "worker did not complete")
            raise ValueError(f"R0 replay failed: {reason[:240]!r}") from exc
        if read_packet(work / "checked.json", completed=True) != packet:
            raise ValueError("Replay output differs from submitted packet")

    for module in MODEL_MODULES:
        build(module)
    if packet is not None:
        build("ProofReplay")
        entry = stage("CheckPacket")
        (work / "proofs.json").write_bytes(packet)
        for name in ("checked.json", "inventory.json"):
            try:
                (work / name).touch(exist_ok=False)
            except FileExistsError as exc:
                raise ValueError("Stale replay output") from exc

        if tests:
            # A malformed submission must reach the checker and leave both outputs empty.
            (work / "proofs.json").write_bytes(packet + b" ")
            try:
                isolated(entry)
            except subprocess.CalledProcessError as exc:
                if b"unexpected encoding" not in (exc.output or b""):
                    raise ValueError("isolated negative control failed before decoding") from exc
                if any((work / name).stat().st_size for name in ("checked.json", "inventory.json")):
                    raise ValueError("rejected packet produced output")
            else:
                raise ValueError("noncanonical packet passed isolated replay")
            (work / "proofs.json").write_bytes(packet)
        checked("CheckPacket")
        policy = model_policy(ROOT, work)
        replay.audit(work, packet, policy, ROOT / "target/quarantine", tests=tests)
        if tests:
            from tools import meter
            meter.prove(stage, build, checked, work, packet)
            from tools import meter_monitor
            meter_monitor.prove(stage, build, checked, work, packet)
            build("ReplayTests")
            build("ProofCoverageTests")
        if bridges is not None:
            for name in ENTRIES:
                unit = source.parent / "crates" / PACKAGE / "src" / f"{name}.rs"
                (work / unit.name).write_bytes(read_unit(unit))
            for name in SOURCE_CONTRACTS:
                shutil.copyfile(source.parent / "contracts" / name, work / name)
            for module in SOURCE_MODULES[:-1]:
                build(module)
            stage("SourceReplay")
            if experiment:
                from tools import proof_coverage, q14

                proof_coverage.exercise_source(source.parent, work, packet, policy, bridges, checked)

                q14.exercise(source.parent, work, packet, policy, bridges, checked)
                return
            checked("SourceReplay", ENTRIES)
            return source_report(work, packet, policy, bridges)
        return

    if tests:
        build("ModelFixtures")
        execute("FixtureTests.lean")
        check_corpus("Lean", execute("Corpus.lean", limit=CORPUS_BYTES))
    compile_producer(work, "ArithmeticProofs", stage, isolated)
    compile_producer(work, "ProofWriter", stage, isolated)
    if tests:
        isolated(stage("M0Tests"))
    (work / "proofs.json").touch(exist_ok=False)
    isolated(stage("ProofExport"))
    print("Isolated proof producer completed.", file=sys.stderr, flush=True)
    return read_packet(work / "proofs.json")


def proof_commands(compiler, source, out, command, *, build=None, packet_path=None):
    repository.require((command == "verify-source") == (build is not None), "wrong source replay scope")
    repository.require(packet_path is None or command == "verify-source", "unexpected packet path")
    if command == "check":
        from tools.benchmark import phase
    if command in ("verify", "verify-source"):
        data = read_packet(PACKET if packet_path is None else packet_path)
    else:
        if command == "proofs" and "LINURA_VERIFY_JOB" in os.environ:
            target = PACKET.parent
            repository.require(not target.is_symlink() and target.resolve() == target, "redirected target")
            target.mkdir(exist_ok=True)
            storage.sync_directory(target.parent)
            storage.reserve(target / "proof-jobs", os.environ["LINURA_VERIFY_JOB"])
        timer = phase("m0.produce_tests") if command == "check" else nullcontext()
        with timer, TemporaryDirectory(dir=out) as work:
            data = lean_phase(compiler, source, Path(work), tests=command == "check")
    # The producer directory and every one of its compiled modules are gone.
    timer = phase("m0.replay_tests") if command == "check" else nullcontext()
    with timer, TemporaryDirectory(dir=out) as work:
        report = lean_phase(compiler, source, Path(work), packet=data, tests=command == "check",
                            bridges=build)
    if command == "verify-source":
        repository.require(report is not None, "missing R0 report")
        return report
    if command == "proofs":
        publish_packet(PACKET, data)
    return data


def check_source_output(output, *, planning):
    """Regression check for the local CLI transcript only. Never import it into replay."""
    from tools import verification

    def records(prefix, expected):
        lines = [line[len(prefix):] for line in output.splitlines() if line.startswith(prefix)]
        repository.require(len(lines) == int(expected), "unexpected source command output")
        if not expected:
            return {}
        rows = json.loads(lines[0], object_pairs_hook=repository.unique_object)
        repository.require(type(rows) is dict and set(rows) == set(ENTRIES), "incomplete source output")
        return rows

    plans = records(b"R0 plan ", True)
    results = records(b"R0 evaluations ", not planning)
    snapshot = dict(format=verification.FORMAT, operation="plan" if planning else "replay", plans=plans)
    if not planning:
        snapshot["evaluations"] = results
    verification.validate_snapshot(snapshot)
    return plans


def check_interface(root, env, packet, plans):
    """Exercise the public CLI in the same producer-free checkout as the build commands."""
    from tools import evidence, verification
    from tools.benchmark import phase

    def call(*args):
        return run_tool([sys.executable, "-I", "-B", "tools/verify.py", *args, "--json"],
                        env=env, cwd=root, timeout=600, limit=evidence.MAX_RECORD)

    supplied = root / "reviewed.json"
    original = read_packet(packet)
    packet.rename(supplied)
    try:
        context = dict(plan=verification._plan_id(plans), entries=len(plans),
                       goals=sum(len(p["graph"]["nodes"]) for p in plans.values()))
        with phase("r0.plan", **context):
            planned = call("plan")
        (root / "plan.json").write_bytes(planned)
        context.update(packet=sha256(original).hexdigest(), proof_bytes=len(original))
        with phase("r0.direct_store", **context) as details:
            checked = call("replay", "--packet", supplied.name, "--expect-plan", "plan.json", "--store", "evidence")
            details["manifest_bytes"] = len(checked)
        saved = root / "evidence" / storage.manifest_name(checked)
        repository.require(saved.read_bytes() == checked, "stored manifest differs from replay")
        from tools import portable_checks
        transported = portable_checks.prepare(verification.inspect_snapshot(saved), original)
        supplied.unlink()
        with phase("r0.stored", **context, manifest_bytes=len(checked)):
            restored = call("replay", "--from-store", str(saved.relative_to(root)))
            repository.require(restored == checked, "stored and direct cold replay differ")
        fresh = json.loads(restored, object_pairs_hook=repository.unique_object)
        portable_checks.check(transported, fresh, original, plans)
        print("Stored and direct cold replay agree without the producer or original packet.", flush=True)
        from tools import reproduction_checks
        reproduction_checks.exercise(checked, restored, original, context)
        from tools import trust_checks

        trust_checks.recover(root, call, saved, context)
        repository.require(not packet.exists(), "replay installed or generated a packet")
    finally:
        if supplied.exists():
            supplied.rename(packet)
        else:
            publish_packet(packet, original)
    (root / "replay.json").write_bytes(checked)
    for operation in ("plan", "replay"):
        snapshot = verification.inspect_snapshot(root / f"{operation}.json")
        repository.require(snapshot["operation"] == operation and snapshot["plans"] == plans,
                           "CLI and build plans differ")
    for args in (("explain", "replay.json"), ("diff", "plan.json", "replay.json")):
        expected = getattr(verification, args[0])(*(root / name for name in args[1:]))
        repository.require(call(*args) == evidence.canonical(expected), "CLI and library reports differ")
    from tools import i4, i5
    i4.check_interface(root, call)
    i5.check_interface(root, call)
    print("Offline CLI matched the library and replayed an explicit packet against the saved plan.", flush=True)
    copy_inputs(root, ("ARCHITECTURE.md", "ROADMAP.md", "docs/qualification.md"))
    try:
        call("qualify", "--expect-plan", "plan.json", "--from-store", str(saved.relative_to(root)))
    except subprocess.CalledProcessError as exc:
        repository.require(exc.returncode == verification.STATUS["INCONCLUSIVE"]
                           and exc.output == evidence.canonical(verification.qualification_gaps(snapshot)),
                           "incorrect qualification report")
        print("Qualification withheld after fresh replay.", flush=True)
    else:
        raise ValueError("experimental replay incorrectly qualified")

    # Change a shared input without changing the arithmetic. The old manifest
    # must fail before replay, but the proof bytes remain useful in a fresh run.
    cases = root / "contracts/source-cases.json"
    prior = cases.read_bytes()
    try:
        cases.write_bytes(prior + b"\n")
        try:
            call("replay", "--from-store", str(saved.relative_to(root)))
        except subprocess.CalledProcessError as exc:
            error = dict(format=verification.FORMAT, operation="error", reason="PLAN_MISMATCH")
            repository.require(exc.returncode == 2 and exc.output == evidence.canonical(error),
                               "stored replay failed outside the plan check")
        else:
            raise ValueError("stale replay passed")
        revised = root / "revised.json"
        revised.write_bytes(call("replay", "--store", "evidence"))
        changes = verification.diff(saved, revised)["entries"]
        portable_checks.reject_stale(transported, verification.inspect_snapshot(revised), original)
        for entry in ENTRIES:
            repository.require(set(changes[entry]["invalidated"]) == set(plans[entry]["statements"]),
                               "partial invalidation of shared input")
        repository.require(len(list(saved.parent.glob("proof-*.json"))) == 1 and saved.read_bytes() == checked,
                           "identical proof duplicated or history changed")
        print("Shared input changed. Both graphs rechecked with one stored proof.", flush=True)
    finally:
        cases.write_bytes(prior)


def cold_replay(data):
    """Run both public consumers after discarding all producer and compiler output."""
    from tools.benchmark import phase

    with TemporaryDirectory(prefix="linura-consumer-") as work:
        root = Path(work).resolve()
        inputs = [*DRIVER_INPUTS, *(f"lean/{module}.lean" for module in CONSUMER)]
        copy_inputs(root, inputs)
        publish_packet(root / "target" / PACKET.name, data)
        cli = [sys.executable, "-I", "-B", "tools/repository.py"]
        env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
        with phase("m0.cold", packet=sha256(data).hexdigest(), proof_bytes=len(data)):
            run_tool([*cli, "verify"], env=env, cwd=root, timeout=600)
        copy_inputs(root, SOURCE_INPUTS)
        absent = ("tools/benchmark.py", "tools/workgroup.py", "tools/platform_checks.py",
                  "lean/Workgroup.lean", "lean/LaunchUse.lean", "lean/LaunchReplay.lean")
        repository.require(all(not (root / name).exists() for name in absent),
                           "cold source replay depends on G1 or measurement tools")
        env.update({key: os.environ[key] for key in ("PATH", "RUSTUP_HOME") if key in os.environ})
        # Planning needs neither a packet nor the proof producer. Compare the
        # two public paths as a regression only. Console output is never proof.
        packet = root / "target" / PACKET.name
        packet.unlink()

        def exercise(command):
            output = run_tool([*cli, command], env=env, cwd=root, timeout=600, limit=256 * 1024)
            print(output.decode("utf-8"), end="", flush=True)
            plan = check_source_output(output, planning=command == "plan-source")
            line, = (line for line in output.splitlines() if line.startswith(b"R0 plan "))
            return plan, line

        planned, original = exercise("plan-source")
        publish_packet(packet, data)
        from tools import verification
        with phase("r0.cold", packet=sha256(data).hexdigest(), proof_bytes=len(data),
                   plan=verification._plan_id(planned)):
            _, replayed = exercise("verify-source")
            repository.require(replayed == original, "standalone and replay plans differ")

        check_interface(root, env, packet, planned)

        # The very same proof packet must not authorize a changed, false
        # contract. Only alter the disposable consumer's copy.
        path = root / "contracts/source-cases.json"
        changed = repository.read_json(path, integer_only=True)
        row = changed["remaining"][0]
        row[2] = (row[2] + 1) % 256
        path.write_text(json.dumps(changed), encoding="ascii")
        try:
            run_tool([*cli, "verify-source"], env=env, cwd=root, timeout=600, limit=256 * 1024,
                     capture_errors=True)
        except subprocess.CalledProcessError as exc:
            output = exc.output or b""
            revised = check_source_output(output, planning=True)["remaining"]
            repository.require(b"unproved remaining clause" in output
                               and revised["request"]["contract"] != planned["remaining"]["request"]["contract"]
                               and revised["statements"]["F"]["cases"] == changed["remaining"]
                               and b"R0 correspondence " not in output
                               and b"R0 evaluations " not in output and b"ACCEPTED" not in output,
                               "changed contract failed outside the clause check or leaked a decision")
            print("Changed remaining contract rejected without a source decision.", flush=True)
        else:
            raise ValueError("wrong required result passed source replay")


def check_version(tool, expected, env, cwd):
    actual = run_tool([tool, "--version"], env=env, cwd=cwd, limit=4096).decode().strip()
    print(actual, flush=True, file=sys.stderr)
    if not actual.startswith(expected):
        raise ValueError(f"Unexpected compiler version, expected {expected}")


def check(command="check", *, packet_path=None, expected_plans=None, diagnostics=True):
    repository.require(packet_path is None or command == "verify-source", "unexpected packet path")
    repository.require(expected_plans is None or command == "verify-source", "unexpected plan constraint")
    with TemporaryDirectory(prefix="linura-verify-") as work:
        out = Path(work).resolve()
        if command != "plan-source":
            lean, digest, archive = lean_pin()
            compiler = extract_lean(out, lean, digest, archive)
            check_version(compiler, f"Lean (version {lean},", {"PATH": "/usr/bin:/bin"}, out)
        if command in ("proofs", "verify"):
            proof_commands(compiler, ROOT / "lean", out, command)
            return
        rust = rust_pin()
        source_only = command in ("verify-source", "plan-source")
        rust_bin = rust_tools(rust, compiler_only=source_only)
        if source_only:
            root = out / "source"
            snapshot = CONSUMER_INPUTS
            copy_inputs(root, snapshot)
        else:
            root = stage_sources(out)
        env = {"PATH": f"{rust_bin}:/usr/bin:/bin", "HOME": work, "TMPDIR": work,
               "CARGO_HOME": str(out / "cargo"), "CARGO_TARGET_DIR": str(out / "target"),
               "CARGO_NET_OFFLINE": "true", "LANG": "C.UTF-8"}

        def run(*args, limit=None, cwd=root):
            return run_tool(args, env=env, cwd=cwd, limit=limit)

        check_version("rustc", f"rustc {rust} ", env, root)
        if source_only:
            from tools import source_decision

            version = run("rustc", "-vV", limit=4096).decode("utf-8").strip()
            repository.require(f"host: {HOST}" in version.splitlines(), "wrong rustc host")
            build = check_units(root, run, version)
            policy = model_policy(root, root / "lean")
            checker = source_checker(root, policy)
            subject = source_identity(root, root / "lean", root / "contracts", root / "crates" / PACKAGE / "src",
                                      policy, build)
            plans = source_decision.plan(root, build, subject, checker, HOST, ENTRIES)
            check_snapshot(root, snapshot)
            check_expected_plan(plans, expected_plans)
            if diagnostics:
                print("R0 plan " + json.dumps(plans, sort_keys=True), flush=True)
                for entry, item in plans.items():
                    print(f"{entry} on {HOST} requires {', '.join(item['statements'])}. "
                          f"Required results [x, y, output] {item['statements']['F']['cases']}", flush=True)
            if command == "plan-source":
                return plans, None
            path = PACKET if packet_path is None else packet_path
            report = proof_commands(compiler, root / "lean", out, command, build=build, packet_path=path)
            results = source_decision.complete(root, plans, read_packet(path), report, checker, HOST, ENTRIES)
            check_snapshot(root, snapshot)
            if diagnostics:
                print("R0 correspondence " + json.dumps(report, sort_keys=True), flush=True)
                for entry, item in results.items():
                    decision = item["decision"]
                    print(f"{entry} on {HOST} (experimental R0) {decision['disposition']} "
                          f"for {len(decision['findings'])} obligations.", flush=True)
                print("R0 evaluations " + json.dumps(results, sort_keys=True), flush=True)
            return plans, results
        from tools import a1, assurance, i4
        from tools.benchmark import phase

        from tools import fifo_cancellation
        fifo_cancellation.exercise(compiler, root, out / "fifo-cancellation")
        from tools import queue_publication
        queue_publication.exercise(compiler, root, out / "queue-publication", run)
        from tools import queue_schedule
        queue_schedule.exercise(compiler, root, out / "observed-queue", run)
        from tools import fifo_checks
        fifo_checks.exercise(compiler, root, out / "fifo-history")
        from tools import fifo_progress
        fifo_progress.exercise(compiler, root, out / "fifo-progress")
        with phase("i4.implication"):
            i4.exercise(compiler)
        from tools import i6
        i6.exercise(compiler, run, out)
        with phase("j1.admission"):
            assurance.run(compiler, root, out / "assurance", run_tool)
        from tools import release_checks
        with phase("s4.coverage"):
            release_checks.exercise(compiler, root, out / "assurance")
        a1.exercise(compiler, root, out, run)
        from tools import partial_buffer
        partial_buffer.exercise(compiler, root, out / "cleanup", run)
        from tools import owned_buffer
        owned_buffer.exercise(compiler, root, out / "ownership", run)
        from tools import fixed_buffer
        fixed_buffer.exercise(compiler, root, out / "buffer", run)
        from tools import buffer_abi
        buffer_abi.exercise(compiler, root, out / "buffer-abi", run)
        from tools import length_field
        length_field.exercise(compiler, root, out / "parser", run)
        from tools import sequence_frames
        sequence_frames.exercise(compiler, root, out / "sequence-frames", run)
        from tools import field_sequence
        field_sequence.exercise(compiler, root, out / "sequences", run)
        from tools import helper_lifetime
        helper_lifetime.exercise(compiler, root, out / "lifetime", run)
        from tools import mutable_checks
        mutable_checks.exercise(compiler, root, out / "mutable-views", run, env)
        from tools import shared_views
        shared_views.exercise(compiler, root, out / "borrow", run, env)
        from tools import span_reborrow
        span_reborrow.exercise(compiler, root, out / "subloans", run, env)
        from tools import buffer_allocation
        buffer_allocation.exercise(out / "allocation", run)
        run("rustc", "-vV")
        from tools import gather_numerics
        gather_numerics.exercise(compiler, root, out / "gather-numerics", run)
        from tools import workgroup
        workgroup.exercise(compiler, root, out / "grid")
        from tools import platform_checks
        platform_checks.exercise(compiler, root, out)
        check_version("cargo", f"cargo {rust} ", env, root)
        from tools import f4
        f4.exercise(compiler, root, out / "a1")
        from tools import f5
        f5.exercise(compiler, root, out / "a1")
        from tools import f6
        f6.exercise(compiler, root, out / "f6")
        check_workspace(json.loads(run("cargo", "metadata", "--format-version", "1",
                                       "--frozen", limit=1024 * 1024)), root)
        from tools import meter_stream
        meter_stream.exercise(root, out / "meter-stream", run)
        from tools import meter
        meter.exercise(root, out / "meter", run)
        from tools import meter_monitor
        meter_monitor.exercise(root, out / "meter-monitor", run)
        from tools import prefix_log
        prefix_log.exercise(compiler, root, out / "prefix-log")
        run("cargo", "fmt", "--all", "--", "--check")
        run("cargo", "clippy", "--frozen", "--workspace", "--all-targets", "--", "-D", "warnings")
        for profile in ("debug", "release"):
            flags = ["--release"] if profile == "release" else []
            run("cargo", "test", "--workspace", "--frozen", *flags)
            run("cargo", "build", "--workspace", "--frozen", *flags)
            binary = out / "target" / profile / PACKAGE
            check_corpus(f"Rust {profile}", run(binary, limit=CORPUS_BYTES))

        data = proof_commands(compiler, root / "lean", out, command)
        from tools import h1
        h1.exercise(compiler, root / "lean", out, data)
        # Q14 uses disposable contracts and never returns a replay report.
        trial = out / "trial"
        copy_inputs(trial, CONSUMER_INPUTS)
        build = check_units(trial, run, run("rustc", "-vV", limit=4096).decode("utf-8").strip())
        with TemporaryDirectory(dir=out) as workdir:
            lean_phase(compiler, trial / "lean", Path(workdir), packet=data, bridges=build, experiment=True)
    # Release the entire build, including the extracted compiler, before a cold replay.
    cold_replay(data)


if __name__ == "__main__":
    try:
        if platform.system() != "Linux" or platform.machine() != "x86_64":
            raise ValueError("The initial toolchain target is Linux x86-64. Use WSL2 on Windows.")
        if sys.argv[1:] == ["bootstrap"]:
            bootstrap()
        elif len(sys.argv) == 3 and sys.argv[1] == "sample":
            from tools import benchmark

            with os.fdopen(int(sys.argv[2]), "w", encoding="ascii") as stream:
                benchmark.sample(check, benchmark.environment(lean_pin(), rust_pin()),
                                 lambda record: json.dump(record, stream, sort_keys=True))
        elif sys.argv[1:] in (["check"], ["proofs"], ["verify"], ["verify-source"], ["plan-source"]):
            check(sys.argv[1])
        else:
            raise ValueError("Expected bootstrap, check, proofs, verify, plan-source or verify-source")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Native build failed: {exc}")
