"""One disposable, static comparison with main. Invoked by queue_overlap on Linux."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import predict_build, predict_integration as prediction  # noqa: E402


def compare(base, number, branch, head, ancestor):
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
        for tree in sorted(trees):
            predict_build.inventory(scratch, tree)
        steps = []
        prediction.integrate(scratch, queue, steps, check=False)
        tree = steps[0]["tree"]
        _, size = predict_build.inventory(scratch, tree)
        checked = prediction.preflight(scratch, base, tree, set())
        return dict(status="checked", tree=tree, source_bytes=size, checks=checked)


if __name__ == "__main__":
    import resource

    # Limit the parser and child Git commands independently of other workers.
    resource.setrlimit(resource.RLIMIT_AS, (768 << 20, 768 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        result = compare(*sys.argv[1:])
    except prediction.Blocked as error:
        # Keep candidate diagnostics local. A broken tool, stale input or
        # timeout must invalidate the run, never look like a local conflict.
        reason = error.details["reason"]
        if reason not in {"already_integrated", "empty_squash", "conflict", "tree_limit",
                          "unsafe_path", "unsupported_entry", "blob_limit", "empty_or_invalid_directory",
                          "whitespace_or_conflict_marker", "duplicate_decision", "python_syntax"}:
            raise SystemExit(1)
        result = dict(status="blocked", reason=reason)
    print(json.dumps(result, sort_keys=True))
