"""One disposable, static comparison with main. Invoked by queue_overlap on Linux."""

import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import predict_build, predict_integration as prediction, repository  # noqa: E402
from tools.repository import require  # noqa: E402

BLOCKERS = {"already_integrated", "empty_squash", "conflict", "tree_limit",
            "unsafe_path", "unsupported_entry", "blob_limit", "empty_or_invalid_directory",
            "whitespace_or_conflict_marker", "duplicate_decision", "python_syntax"}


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
    request = json.loads(data, object_pairs_hook=repository.unique_object)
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


def validated_blobs(result, shared):
    """Only complete checked responses can contribute to the following wave."""
    require(type(result) is dict, "malformed worker result")
    if result.get("status") == "blocked":
        require(set(result) == {"status", "reason"} and type(result["reason"]) is str
                and result["reason"] in BLOCKERS, "invalid preflight blocker")
        return []
    require(set(result) == {"status", "tree", "source_bytes", "checks", "syntax", "blobs"}
            and result["status"] == "checked" and type(result["tree"]) is str
            and re.fullmatch("[0-9a-f]{40}", result["tree"]) and result["tree"] != "0" * 40
            and type(result["source_bytes"]) is int and 0 <= result["source_bytes"] <= predict_build.MAX_BYTES,
            "invalid preflight result")
    checks = result["checks"]
    require(type(checks) is dict and set(checks) == {"python_files", "decision_numbers", "diff_check"}
            and checks["diff_check"] == "clean"
            and all(type(checks[k]) is int and 0 <= checks[k] <= predict_build.MAX_ENTRIES
                    for k in ("python_files", "decision_numbers")), "invalid preflight checks")
    blobs = result.pop("blobs")
    require(type(blobs) is list and len(blobs) <= checks["python_files"]
            and bool(blobs) == bool(checks["python_files"])
            and all(type(oid) is str and re.fullmatch("[0-9a-f]{40}", oid) and oid != "0" * 40 for oid in blobs)
            and blobs == sorted(set(blobs)), "invalid worker syntax inventory")
    counts = result["syntax"]
    require(type(counts) is dict and all(type(n) is int for n in counts.values())
            and counts == dict(shared=len(shared.intersection(blobs)), parsed=len(set(blobs) - shared)),
            "inconsistent syntax work")
    return blobs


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
        if reason not in BLOCKERS:
            raise SystemExit(1)
        result = dict(status="blocked", reason=reason)
    prediction.check_runtime(runtime)
    print(json.dumps(dict(result, runtime=runtime, request=prediction.identity([sys.argv[1:], previous])),
                     sort_keys=True))
