"""One disposable, static comparison with main. Invoked by queue_overlap on Linux."""

import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import predict_build, predict_integration as prediction  # noqa: E402


def compare(base, number, branch, head, ancestor, *, previous=()):
    queue = prediction.plan(("refs/remotes/origin/main", base),
                            [(number, "refs/remotes/origin/" + branch, head)], ())
    with TemporaryDirectory(prefix="queue-prepare-") as directory:
        scratch = Path(directory)
        pins = [queue["base"], *queue["candidates"]]
        prediction.objects(Path.cwd(), scratch, pins)
        if prediction.text(scratch, "merge-base", "--all", base, head) != ancestor:
            raise ValueError("merge base changed")
        # Bound all three inputs, including files deleted on both branches,
        # before the merge. Check the combined size again before parsing it.
        trees = {pin["tree"] for pin in pins}
        trees.add(prediction.text(scratch, "rev-parse", ancestor + "^{tree}"))
        inventory = {tree: predict_build.inventory(scratch, tree) for tree in sorted(trees)}
        steps = []
        prediction.integrate(scratch, queue, steps, check=False)
        tree = steps[0]["tree"]
        entries, size = inventory.get(tree) or predict_build.inventory(scratch, tree)
        # Only the trusted coordinator supplies this private, per-scan input.
        # The exact result tree, path limits, modes and diff are always checked.
        current = {item[1] for path, item in entries.items() if item and str(path).endswith(".py")}
        shared = current.intersection(previous)
        parsed = {oid.encode("ascii") for oid in shared}
        checked = prediction.preflight(scratch, base, tree, parsed)
        if {oid.decode("ascii") for oid in parsed} != current:
            raise ValueError("incomplete parser inventory")
        return dict(status="checked", tree=tree, source_bytes=size, checks=checked,
                    syntax=dict(shared=len(shared), parsed=len(current - shared)), blobs=sorted(current))


def seed(data, runtime):
    """Consume only bounded coordinator input from this scan."""
    if len(data) > 256 * 1024:
        raise ValueError("oversized parser inventory")
    request = json.loads(data)
    if request is None:
        return ()
    if (type(request) is not dict or set(request) != {"runtime", "parsed"}
            or request["runtime"] != runtime):
        raise ValueError("different parser environment")
    previous = request["parsed"]
    if not (type(previous) is list and len(previous) <= 2 * predict_build.MAX_ENTRIES
            and all(isinstance(oid, str) and re.fullmatch("[0-9a-f]{40}", oid) for oid in previous)
            and previous == sorted(set(previous))):
        raise ValueError("invalid parser inventory")
    return previous


if __name__ == "__main__":
    import resource

    # Limit the parser and child Git commands independently of other workers.
    resource.setrlimit(resource.RLIMIT_AS, (768 << 20, 768 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.nice(10)
    try:
        # Never accept a cache path, environment override or remote report.
        runtime = prediction.runtime()
        previous = seed(sys.stdin.buffer.read(256 * 1024 + 1), runtime)
        result = compare(*sys.argv[1:], previous=previous)
    except prediction.Blocked as error:
        # Keep candidate diagnostics local. A broken tool, stale input or
        # timeout must invalidate the run, never look like a local conflict.
        reason = error.details["reason"]
        if reason not in {"already_integrated", "empty_squash", "conflict", "tree_limit",
                          "unsafe_path", "unsupported_entry", "blob_limit", "empty_or_invalid_directory",
                          "whitespace_or_conflict_marker", "duplicate_decision", "python_syntax"}:
            raise SystemExit(1)
        result = dict(status="blocked", reason=reason)
    prediction.check_runtime(runtime)
    print(json.dumps(dict(result, runtime=runtime), sort_keys=True))
