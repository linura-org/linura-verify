"""Inspect all submitted histories independently. No merge or verification authority."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryFile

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


def scan(repo, repository, base, rows):
    refs = pins(repository, base, rows)
    check_refs(repo, refs)
    require(git(repo, "rev-parse", "--is-shallow-repository") == "false\n", "shallow history")
    require(git(repo, "cat-file", "-t", base) == "commit\n", "expected base commit")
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
        answers.append(dict(number=number, head=head, ancestor=ancestor, changed=len(delta),
                            shared_with_main=sorted(delta & landed[ancestor]),
                            shared_with_earlier=[[n, len(delta & earlier)] for n, earlier in touched.items()
                                                 if not delta.isdisjoint(earlier)],
                            contains_heads=dependencies,
                            reversed_dependencies=[n for n in dependencies if n > number]))
        touched[number] = delta
    conflicts = [dict(number=k, claims=sorted(v, key=lambda x: (str(x[0]), x[1])))
                 for k, v in sorted(owners.items()) if len({path for _, path in v}) > 1]
    check_refs(repo, refs)
    return dict(advisory_only=True, repository=repository, base=base, queue=rows,
                candidates=answers, competing_decisions=conflicts)


def main():
    require(len(sys.argv) == 3, "expected repository and base SHA")
    data = sys.stdin.buffer.read(MAX_SNAPSHOT + 1)
    require(len(data) <= MAX_SNAPSHOT, "oversized snapshot")
    result = scan(Path.cwd(), sys.argv[1], sys.argv[2], json.loads(data))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RecursionError, OSError, subprocess.TimeoutExpired) as error:
        print(f"Discard queue scan ({type(error).__name__})", file=sys.stderr)
        raise SystemExit(1)
