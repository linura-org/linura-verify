"""Inspect all submitted histories independently. No merge or verification authority."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import predict_integration as prediction  # noqa: E402

WORKERS = 2
MAX_PREPARATIONS = 4
LIMIT = 100
MAX_SNAPSHOT = 128 * 1024
MAX_COMMITS = 4096
MAX_PATHS = 8192
MAX_GIT_BYTES = 1024 * 1024
MAX_TOTAL_PATHS = 65536
ENV = dict(PATH=os.defpath, LC_ALL="C", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
           GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(repo, *args):
    # Only use a trusted complete repository. Do not execute or check out a PR.
    with TemporaryFile() as output:
        result = subprocess.run(["git", "-C", repo, "-c", "core.hooksPath=" + os.devnull,
                                 "-c", "core.fsmonitor=false", *args],
                                stdin=subprocess.DEVNULL, stdout=output,
                                stderr=subprocess.DEVNULL, env=ENV, timeout=20)
        require(result.returncode == 0, "missing pin, ambiguous history or Git failure")
        require(output.tell() <= MAX_GIT_BYTES, "oversized Git response")
        output.seek(0)
        return output.read(MAX_GIT_BYTES).decode("utf-8")


def paths(value):
    names = value.split("\0")
    require(names.pop() == "" and len(names) <= MAX_PATHS, "unsupported path inventory")
    return set(names)


def changed(repo, start, end):
    return paths(git(repo, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                     "--name-only", "-z", start, end, "--"))


def decisions(repo, rev):
    names = paths(git(repo, "ls-tree", "-r", "--name-only", "-z", rev, "--", "docs/decisions/"))
    return {path: int(match[1]) for path in names
            if (match := re.fullmatch(r"docs/decisions/([0-9]+)-[^/]+\.md", path))}


def pins(repository, base, rows):
    require(type(rows) is list and len(rows) <= LIMIT, "invalid queue size")
    require(isinstance(repository, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", repository),
            "invalid repository")
    refs = {"refs/remotes/origin/main": base}
    previous = 0
    for row in rows:
        require(type(row) is list and len(row) == 5, "invalid queue row")
        number, origin, branch, oid, target = row
        require(type(number) is int and previous < number <= 2**53 - 1, "invalid FIFO order")
        require(origin == repository and target == "main", "unsupported repository or base")
        require(isinstance(branch, str) and re.fullmatch(r"[a-zA-Z0-9._/-]{1,256}", branch)
                and ".." not in branch and "//" not in branch and not branch.startswith("/"),
                "unsupported branch")
        ref = "refs/remotes/origin/" + branch
        require(ref not in refs, "repeated branch")
        refs[ref] = oid
        previous = number
    require(all(isinstance(oid, str) and re.fullmatch(r"[0-9a-f]{40}", oid)
                for oid in refs.values()), "invalid commit")
    require(len(set(refs.values())) == len(refs), "repeated commit")
    return refs


def check_refs(repo, refs):
    output = git(repo, "show-ref", "--verify", *refs)
    require(sorted(output.splitlines()) == sorted(oid + " " + ref for ref, oid in refs.items()),
            "stale queue")


def preflight(repo, base, row, ancestor, parsed=()):
    number, _, branch, head, _ = row
    worker = Path(__file__).resolve().with_name("queue_preflight.py")
    # Only the trusted worker writes to stdout. Never forward diagnostics
    # (including Python warnings containing source excerpts) to Actions.
    # GNU timeout applies to the whole process group, including any running
    # Git child. The parent owns cleanup even if the worker has been killed.
    with TemporaryDirectory(prefix="queue-worker-") as directory:
        result = subprocess.run(
            ["timeout", "--kill-after=2s", "58s", sys.executable, "-I", "-B", worker,
             base, str(number), branch, head, ancestor],
            input=json.dumps(parsed or None).encode("ascii"), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(ENV, TMPDIR=directory), cwd=repo, timeout=65, check=True)
    outcome = json.loads(result.stdout)
    prediction.check_runtime(outcome.pop("runtime"))
    return outcome


# Trusted coordination hints, never declarations supplied by a PR. These
# deliberately overestimate some dependencies. Keep them close to their
# owners in repository.outputs, native, incremental_build and forecast_queue.
GENERATED = {
    "status": {"contracts/claims.json", "ARCHITECTURE.md", "ROADMAP.md", "docs/qualification.md",
               "tools/repository.py", "docs/first-profile.md", "STATUS.md"},
    "lean-bundle": {"lean-toolchain", "tools/lean-linux.sha256", "tools/lean_reuse.py",
                    "tools/incremental_build.py", "lean/SliceBounds.lean", "lean/LengthField.lean",
                    "lean/FixedBuffer.lean", "lean/FifoHistory.lean"},
    "cargo-lock": {"Cargo.lock", "Cargo.toml"},
}
CONTRACTS = {
    "replay": {"tools/replay.py", "tools/verification.py", "tools/verify.py", "tools/trust.py",
               "tools/source_decision.py", "tools/evidence.py", "contracts/evidence-v1.schema.json"},
    "measurements": {"tools/benchmark.py", "tools/real_workload.py", "tools/duplicate_builds.py",
                     "tools/budget.py", "tools/measurement_scope.py", "tools/h5_calibration.py"},
    "forecast": {"tools/predict_integration.py", "tools/predict_build.py", "tools/forecast_build.py",
                 "tools/forecast_queue.py", "tools/queue_overlap.py", "tools/queue_preflight.py",
                 ".github/workflows/forecast.yml", ".github/workflows/queue-overlap.yml"},
    "execution": {"tools/cold.py", "tools/native.py", "tools/suite.py", "tools/cargo_offline.py",
                  "tools/lean_reuse.py", ".github/workflows/ci.yml"},
}


def footprint(delta):
    """Match known consumers and producers without parsing candidate code."""
    semantic, generated, resources = set(), set(), set()
    for path in delta:
        if path.startswith("tests/test_") and path.endswith(".py"):
            path = "tools/" + path[len("tests/test_"):]
        if path.startswith(("tools/", "lean/")) and path.endswith((".py", ".lean")):
            name = Path(path).stem.removesuffix("Tests").replace("_", "").lower()
            semantic.add("module:" + name)
        for group, files in CONTRACTS.items():
            if path in files:
                semantic.add(group)
        for group, files in GENERATED.items():
            if path in files:
                generated.add(group)
        if path.startswith("docs/badges/"):
            generated.add("status")
        if path.endswith("/Cargo.toml"):
            generated.add("cargo-lock")
        if path.startswith("lean/") or path in GENERATED["lean-bundle"]:
            resources.add("lean")
        if path.startswith(("crates/", "profiles/")) or path in {"Cargo.lock", "Cargo.toml", "rust-toolchain.toml"}:
            resources.add("rust")
        if path.startswith(".github/workflows/"):
            resources.add("actions")
    return semantic, generated, resources


def annotate_dependencies(answers, touched):
    """FIFO edges point only to earlier work. Reversed stacks are separately blocked."""
    previous = {}
    costs = {}
    for item in answers:
        number = item["number"]
        semantic, generated, resources = footprint(touched[number])
        item["resources"] = sorted(resources)
        # Relative cost model calibrated on checkout 71da7af. This is
        # never a timeout, threshold for acceptance or candidate input.
        python = sum(path.endswith(".py") for path in touched[number])
        item["estimated_ms"] = 2700 + 16 * python
        item["semantic_after"] = [n for n, (s, _) in previous.items() if not semantic.isdisjoint(s)]
        item["generated_after"] = [n for n, (_, g) in previous.items() if not generated.isdisjoint(g)]
        previous[number] = semantic, generated
        costs[number] = 1
    for item in reversed(answers):
        number = item["number"]
        item["chain_length"] = costs[number]
        for n in (item["contains_heads"] + [n for n, _ in item["shared_with_earlier"]]
                  + item["semantic_after"] + item["generated_after"]):
            if n < number:
                costs[n] = max(costs[n], costs[number] + 1)


def available():
    """Reserve a processor where possible. Failed capacity reads allow serial work only."""
    from tools import suite

    try:
        memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        capacity = suite.capacity(len(os.sched_getaffinity(0)), memory, Path("/sys/fs/cgroup"))
    except (OSError, ValueError, AttributeError):
        return 1
    return 1 if suite.memory_busy() else max(1, min(WORKERS, capacity - 1))


def schedule(rows, answers, conflicts, turn, *, workers=WORKERS):
    require(type(workers) is int and 1 <= workers <= WORKERS, "invalid preparation capacity")
    require(type(turn) is int and 1 <= turn < 2**53, "invalid preparation turn")
    contested = {owner for conflict in conflicts for owner, _ in conflict["claims"]}
    reversed_heads = {n for item in answers for n in item["reversed_dependencies"]}
    pending = []
    for index, (row, item) in enumerate(zip(rows, answers, strict=True)):
        if index < 2:
            reason = "fifo_forecast"
        elif item["contains_heads"] or item["number"] in reversed_heads:
            reason = "stack"
        elif item["number"] in contested:
            reason = "decision_collision"
        elif item["shared_with_earlier"]:
            reason = "shared_path"
        elif item["generated_after"]:
            reason = "generated_output"
        elif item["semantic_after"]:
            reason = "semantic_dependency"
        else:
            pending.append((row, item))
            continue
        item["preparation"] = dict(status="deferred", reason=reason)

    # A rotating reservation prevents starvation. Prefer longer downstream
    # chains. Bound cost-based reordering to one FIFO window of eligible work.
    batches = [[] for _ in range(MAX_PREPARATIONS // WORKERS)]
    if pending:
        reserved = pending[(turn - 1) % len(pending)][0][0]
        windows = {row[0]: index // MAX_PREPARATIONS for index, (row, _) in enumerate(pending)}
        pending.sort(key=lambda pair: (pair[0][0] != reserved, -pair[1]["chain_length"],
                                       windows[pair[0][0]], pair[1]["estimated_ms"], pair[0][0]))
    for row, item in pending:
        for index, batch in enumerate(batches):
            if len(batch) < workers and all(set(item["resources"]).isdisjoint(other["resources"])
                                            for _, other in batch):
                item["wave"] = index + 1
                batch.append((row, item))
                break
        else:
            reason = "batch_limit" if all(len(b) == workers for b in batches) else "resource_limit"
            item["preparation"] = dict(status="deferred", reason=reason)
    return [batch for batch in batches if batch]


def prepare(repo, refs, base, rows, answers, conflicts, turn, runtime, workers):
    batches = schedule(rows, answers, conflicts, turn, workers=workers)
    shared = set()
    # Syntax facts live only in this function. Do not retain successful
    # candidate verdicts, a previous queue report or failed partial parses.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for batch in batches:
            seed = (dict(runtime=runtime, parsed=sorted(shared)),) if shared else ()
            jobs = [pool.submit(preflight, repo, base, row, item["ancestor"], *seed) for row, item in batch]
            checked = set()
            for (_, item), job in zip(batch, jobs, strict=True):
                result = job.result()
                if result["status"] == "checked":
                    blobs = result.pop("blobs")
                    require(type(blobs) is list and len(blobs) <= result["checks"]["python_files"]
                            and all(type(oid) is str and re.fullmatch("[0-9a-f]{40}", oid) for oid in blobs)
                            and blobs == sorted(set(blobs)), "invalid worker syntax inventory")
                    require(result["syntax"] == dict(shared=len(shared.intersection(blobs)),
                                                     parsed=len(set(blobs) - shared)),
                            "inconsistent syntax work")
                    checked.update(blobs)
                else:
                    require(result["status"] == "blocked" and set(result) == {"status", "reason"},
                            "invalid preflight status")
                item["preparation"] = result
            check_refs(repo, refs)
            prediction.check_runtime(runtime)
            shared.update(checked)


def scan(repo, repository, base, rows, *, test_later=False, turn=1, budgeted=False):
    refs = pins(repository, base, rows)
    check_refs(repo, refs)
    require(git(repo, "rev-parse", "--is-shallow-repository") == "false\n", "shallow history")
    require(git(repo, "cat-file", "-t", base) == "commit\n", "expected base commit")
    runtime = prediction.runtime()
    tree = git(repo, "rev-parse", base + "^{tree}").strip()
    current = decisions(repo, base)
    owners = {}
    for path, key in current.items():
        owners.setdefault(key, []).append(["main", path])
    heads = {row[3]: row[0] for row in rows}
    answers, touched, landed = [], {}, {}
    for number, _, _, head, _ in rows:
        require(git(repo, "cat-file", "-t", head) == "commit\n", "expected candidate commit")
        ancestors = git(repo, "merge-base", "--all", base, head).splitlines()
        require(len(ancestors) == 1, "ambiguous merge base")
        ancestor = ancestors[0]
        if ancestor not in landed:
            landed[ancestor] = changed(repo, ancestor, base)
        delta = changed(repo, ancestor, head)
        require(sum(map(len, landed.values())) + sum(map(len, touched.values())) + len(delta)
                <= MAX_TOTAL_PATHS, "too many queued paths")
        commits = git(repo, "rev-list", "--max-count=" + str(MAX_COMMITS + 1),
                      head, "--not", base).splitlines()
        require(len(commits) <= MAX_COMMITS, "too many queued commits")
        dependencies = sorted(heads[c] for c in commits if c in heads and c != head)
        for path, key in decisions(repo, head).items():
            if path in delta and path not in current:
                owners.setdefault(key, []).append([number, path])
        answers.append(dict(number=number, head=head, tree=git(repo, "rev-parse", head + "^{tree}").strip(),
                            ancestor=ancestor, changed=len(delta),
                            shared_with_main=sorted(delta & landed[ancestor]),
                            shared_with_earlier=[[n, len(delta & earlier)] for n, earlier in touched.items()
                                                 if not delta.isdisjoint(earlier)],
                            contains_heads=dependencies,
                            reversed_dependencies=[n for n in dependencies if n > number]))
        touched[number] = delta
    conflicts = [dict(number=k, claims=sorted(v, key=lambda x: (str(x[0]), x[1])))
                 for k, v in sorted(owners.items()) if len({path for _, path in v}) > 1]
    check_refs(repo, refs)
    annotate_dependencies(answers, touched)
    workers = available() if budgeted else WORKERS
    if test_later:
        prepare(repo, refs, base, rows, answers, conflicts, turn, runtime, workers)
    prediction.check_runtime(runtime)
    check_refs(repo, refs)
    report = dict(advisory_only=True, repository=repository, base=base, base_tree=tree, queue=rows,
                  runtime=runtime, candidates=answers, competing_decisions=conflicts,
                  preparation_turn=turn if test_later else None, workers=workers if test_later else 0)
    return dict(report, prediction=prediction.identity(report))


def main():
    test_later = sys.argv[1:2] == ["--prepare"]
    args = sys.argv[2:] if test_later else sys.argv[1:]
    budgeted = test_later and args[:1] == ["--budgeted"]
    if budgeted:
        args = args[1:]
    require(len(args) == 2, "expected repository and base SHA")
    data = sys.stdin.buffer.read(MAX_SNAPSHOT + 1)
    require(len(data) <= MAX_SNAPSHOT, "oversized snapshot")
    result = scan(Path.cwd(), *args, json.loads(data), test_later=test_later, budgeted=budgeted,
                  turn=int(os.environ.get("LINURA_QUEUE_TURN", "1")) if test_later else 1)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RecursionError, OSError, subprocess.SubprocessError, prediction.Blocked) as error:
        print(f"Discard queue scan ({type(error).__name__})", file=sys.stderr)
        raise SystemExit(1)
