"""Predict local FIFO squash trees. No checkout, network, candidate execution or CI authority."""

import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

FORMAT = "linura-verify.integration-prediction/v1"
LIMIT = 100
# Never inherit transport, credential, replacement-object or per-user Git settings.
ENV = dict(PATH=os.defpath, LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
           GIT_ATTR_NOSYSTEM="1", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
           GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
           GIT_AUTHOR_NAME="Prediction", GIT_COMMITTER_NAME="Prediction",
           GIT_AUTHOR_EMAIL="local@example.invalid", GIT_COMMITTER_EMAIL="local@example.invalid",
           GIT_AUTHOR_DATE="2000-01-01T00:00:00Z", GIT_COMMITTER_DATE="2000-01-01T00:00:00Z")


class Blocked(Exception):
    def __init__(self, reason, **details):
        self.details = dict(reason=reason, **details)


def identity(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def runtime():
    """Fingerprint trusted code and local tools. Never load a candidate configuration."""
    directory = Path(__file__).resolve().parents[1]
    drivers = ("tools/predict_integration.py", "tools/predict_build.py", "tools/forecast_build.py",
               "tools/forecast_queue.py", "tools/queue_overlap.py", "tools/queue_preflight.py",
               ".github/workflows/forecast.yml", ".github/workflows/queue-overlap.yml",
               "tools/suite.py", "tools/native.py", "tools/storage.py", "tools/repository.py",
               "lean-toolchain", "tools/lean-linux.sha256", "rust-toolchain.toml")
    git = shutil.which("git", path=ENV["PATH"])
    if git is None:
        raise Blocked("missing_git")
    files = {path: directory / path for path in drivers}
    for path in ("tools/forecast_freshness.py", "tools/forecast_snapshot.sh"):
        if (directory / path).exists():
            files[path] = directory / path
    files.update(python=Path(sys.executable), git=Path(git))
    return identity(dict(files={name: sha256(path.read_bytes()).hexdigest() for name, path in files.items()},
                         interpreter=sys.version, git_environment=ENV, limit=LIMIT))


def check_runtime(expected):
    if runtime() != expected:
        raise Blocked("changed_prediction_runtime")


def git(repo, *args, allow=()):
    try:
        result = subprocess.run(["git", "-C", repo, "-c", "core.hooksPath=" + os.devnull,
                                 "-c", "core.fsmonitor=false", "-c", "gc.auto=0", *args],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env=ENV, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        raise Blocked("git_unavailable_or_timeout", command=args[0]) from None
    if result.returncode and result.returncode not in allow:
        raise Blocked("git_failed", command=args[0])
    return result.returncode, result.stdout


def text(repo, *args):
    return git(repo, *args)[1].decode("utf-8").rstrip("\n")


def pin(ref, commit):
    if not ref.startswith("refs/") or not re.fullmatch(r"[a-zA-Z0-9._/-]{1,256}", ref):
        raise Blocked("invalid_ref")
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise Blocked("invalid_commit")
    return dict(ref=ref, commit=commit)


def plan(base, candidates, requires):
    if not 1 <= len(candidates) <= LIMIT:
        raise Blocked("queue_size")
    rows = {}
    refs, heads = {base[0]}, {base[1]}
    for number, ref, commit in candidates:
        if not re.fullmatch(r"[1-9][0-9]{0,9}", number):
            raise Blocked("invalid_number")
        if number in rows or ref in refs or commit in heads:
            raise Blocked("duplicate_candidate", number=int(number))
        rows[number] = dict(number=int(number), **pin(ref, commit), requires=[])
        refs.add(ref)
        heads.add(commit)
    order = list(rows)
    for number, earlier in requires:
        if number not in rows or earlier not in rows or order.index(earlier) >= order.index(number):
            raise Blocked("missing_or_late_dependency")
        dependencies = rows[number]["requires"]
        if int(earlier) in dependencies:
            raise Blocked("duplicate_dependency")
        dependencies.append(int(earlier))
    return dict(base=pin(*base), candidates=list(rows.values()))


def check_pins(repo, pins):
    for item in pins:
        ref = item["ref"]
        status, data = git(repo, "show-ref", "--hash", "--verify", ref, allow=(1, 128))
        if status or data != (item["commit"] + "\n").encode("ascii"):
            raise Blocked("stale_or_missing_ref", ref=ref)


def objects(repo, scratch, pins):
    location, algorithm, shallow = text(repo, "rev-parse", "--path-format=absolute", "--git-path",
                                        "objects", "--show-object-format", "--is-shallow-repository").splitlines()
    if shallow != "false" or algorithm not in ("sha1", "sha256") or not Path(location).is_absolute():
        raise Blocked("unsupported_repository")
    git(scratch, "init", "--bare", "--template=", "--object-format=" + algorithm)
    # Merge objects and synthetic commits live only here. No source index, attributes
    # from a worktree, remotes, hooks, custom merge drivers or replacement refs.
    (scratch / "objects/info").mkdir(exist_ok=True)
    (scratch / "objects/info/alternates").write_text(location + "\n", encoding="utf-8")
    # A missing historical object can otherwise go unnoticed on a fast-forward.
    git(scratch, "rev-list", "--objects", "--quiet", "--missing=error", *(p["commit"] for p in pins))
    for item in pins:
        oid = item["commit"]
        if len(oid) != (40 if algorithm == "sha1" else 64) or text(scratch, "cat-file", "-t", oid) != "commit":
            raise Blocked("not_a_commit", ref=item["ref"])
        item["tree"] = text(scratch, "rev-parse", oid + "^{tree}")


def preflight(repo, parent, tree, parsed):
    """Data-only checks. Never import, check out or run a candidate file."""
    if git(repo, "diff", "--no-ext-diff", "--no-textconv", "--check", parent, tree, "--", allow=(2,))[0]:
        raise Blocked("whitespace_or_conflict_marker")
    decisions = set()
    count = 0
    for entry in git(repo, "ls-tree", "-rlz", tree)[1].split(b"\0")[:-1]:
        fields, raw = entry.split(b"\t", 1)
        mode, _, oid, size = fields.split()
        name = raw.decode("utf-8")
        match = re.fullmatch(r"docs/decisions/([0-9]+)-[^/]+\.md", name)
        if match:
            number = match[1].lstrip("0") or "0"
            if number in decisions:
                raise Blocked("duplicate_decision", number=number)
            decisions.add(number)
        if not name.endswith(".py"):
            continue
        if mode not in (b"100644", b"100755") or int(size) > 1024 * 1024:
            raise Blocked("unsupported_python_input", file=name)
        count += 1
        if oid not in parsed:
            blob = git(repo, "cat-file", "blob", oid.decode("ascii"))[1]
            try:
                ast.parse(blob.decode("utf-8-sig"))
            except (SyntaxError, ValueError, RecursionError):
                raise Blocked("python_syntax", file=name) from None
            parsed.add(oid)
    return dict(python_files=count, decision_numbers=len(decisions), diff_check="clean")


def integrate(repo, queue, steps, check):
    parent = queue["base"]["commit"]
    before = queue["base"]["tree"]
    previous, touched, parsed = [], set(), set()
    for item in queue["candidates"]:
        head = item["commit"]
        step = dict(number=item["number"], head=head, parent_tree=before)
        steps.append(step)
        # A later candidate already included in an earlier head cannot be
        # reviewed as its own FIFO change. Forward stacks still use squash ancestry.
        if previous and head not in text(repo, "merge-base", "--independent", *previous, head).splitlines():
            raise Blocked("reversed_dependency")
        status, bases = git(repo, "merge-base", "--all", parent, head, allow=(1,))
        if status or len(bases.splitlines()) != 1:
            raise Blocked("missing_or_ambiguous_merge_base")
        ancestor = bases.decode("ascii").strip()
        if ancestor == head:
            raise Blocked("already_integrated")
        step["merge_base"] = ancestor
        paths = git(repo, "diff", "--name-only", "--no-renames", "--no-ext-diff", "--no-textconv",
                    "-z", ancestor, head, "--")[1].decode("utf-8").split("\0")[:-1]
        step["overlap"] = sorted(touched.intersection(paths))
        status, output = git(repo, "merge-tree", "--write-tree", "--name-only", "-z", parent, head, allow=(1,))
        tree, *rest = output.decode("utf-8").split("\0")
        if status:
            raise Blocked("conflict", paths=sorted(rest[:rest.index("")]))
        if tree == before:
            raise Blocked("empty_squash")
        step["tree"] = tree
        if check:
            step["preflight"] = preflight(repo, parent, tree, parsed)
        # A squash has only the prior base as parent. Adding the PR head as a
        # second parent would silently change later merge bases on stacked PRs.
        parent = text(repo, "commit-tree", tree, "-p", parent, "-m", "Advisory FIFO prediction")
        before = tree
        touched.update(paths)
        previous.append(head)


def predict(repo, base, candidates, *, requires=(), check=False):
    result = dict(format=FORMAT, advisory_only=True, preflight_requested=check, steps=[])
    try:
        queue = plan(base, candidates, requires)
        pins = [queue["base"], *queue["candidates"]]
        result["queue"] = queue
        result["runtime"] = runtime()
        check_pins(repo, pins)
        with TemporaryDirectory(prefix="verify-predict-") as directory:
            scratch = Path(directory)
            objects(repo, scratch, pins)
            try:
                integrate(scratch, queue, result["steps"], check)
            finally:
                check_pins(repo, pins)
                check_runtime(result["runtime"])
        result["status"] = "predicted"
        result["prediction"] = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    except Blocked as error:
        if error.details["reason"] in ("stale_or_missing_ref", "changed_prediction_runtime", "missing_git"):
            result["steps"].clear()
        result.update(status="blocked", failure=error.details)
    except (ValueError, OSError):
        result["steps"].clear()
        result.update(status="blocked", failure=dict(reason="unsupported_git_data_or_storage"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--base", nargs=2, metavar=("REF", "COMMIT"), required=True)
    parser.add_argument("--candidate", nargs=3, metavar=("PR", "REF", "COMMIT"), required=True, action="append")
    parser.add_argument("--requires", nargs=2, metavar=("PR", "EARLIER_PR"), action="append", default=[])
    parser.add_argument("--preflight", action="store_true", help="check whitespace, Python syntax and ADR numbers")
    args = parser.parse_args()
    result = predict(args.repo, args.base, args.candidate, requires=args.requires, check=args.preflight)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "predicted" else 1


if __name__ == "__main__":
    raise SystemExit(main())
