"""C5. Extract the three order sites from the pinned one-slot harness."""

from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import a4, r0  # noqa: E402
from tools.repository import require  # noqa: E402

PROFILE = "profiles/publication/handoff.rs"
FORMAT = "linura-verify.publication-source-map/v1"
DRIVER = "96ad2654283616d86eb39e7b471301fb96d91ffa2920cadf29406d932ba0231a"
# All other bytes, including payload order, actual wait arguments and
# statement order, stay pinned. Only the two stores and shared poll vary.
SITES = ((b"counter.load(Ordering::", b"Acquire"),
         (b"ready.store(i + 1, Ordering::", b"Release"),
         (b"free.store(i + 1, Ordering::", b"Release"))


def project(source):
    require(type(source) is bytes and 0 < len(source) <= r0.MAX_SOURCE,
            "invalid publication source")
    normalized, flags = source, []
    for site, strong in SITES:
        require(source.count(site) == 1, "missing or repeated handoff")
        hit = re.search(re.escape(site) + rb"([A-Za-z]+)\)", source)
        require(hit and hit[1] in (strong, b"Relaxed"), "unsupported handoff order")
        flags.append(hit[1] == strong)
        normalized = normalized.replace(site + hit[1], site + strong)
    require(sha256(normalized).hexdigest() == DRIVER, "unreviewed publication protocol")
    poll, publish, reuse = flags
    return publish, poll, reuse, poll


def map_source(path, source):
    require(type(path) is str and path == PROFILE, "unexpected publication source path")
    require(all(project(source)), "weakened publication handoff")

    def span(start, after):
        # The complete checked-in driver including these delimiters is pinned.
        end = source.index(after, start)
        return dict(start=start, end=end, bytes=sha256(source[start:end]).hexdigest())

    start = b"scope.spawn(|| {"
    first = source.index(start)
    second = source.index(start, first + len(start))
    spans = dict(wait=span(source.index(b"fn wait("), b"\n\nfn main"),
                 producer=span(first, b");\n        scope.spawn"),
                 consumer=span(second, b");\n    });"))
    return dict(format=FORMAT, path=path, source=sha256(source).hexdigest(),
                orders={"poll": "Acquire", "publish": "Release", "read": "Relaxed", "return": "Release"},
                spans=spans, obligations=("single-writer-payload", "ready-release", "ready-acquire",
                                          "relaxed-payload-read", "free-release", "free-acquire"))


def repository_map(root):
    files = a4.read_crate(Path(root).absolute() / "profiles/publication")
    require(set(files) == {"handoff.rs"}, "wrong publication inventory")
    return map_source(PROFILE, files["handoff.rs"])


def variants(source):
    require(sha256(source).hexdigest() == DRIVER, "expected reviewed publication harness")
    for poll, publish, reuse in product((True, False), repeat=3):
        code = source
        for enabled, (site, strong) in zip((poll, publish, reuse), SITES, strict=True):
            if not enabled:
                code = code.replace(site + strong, site + b"Relaxed")
        edges = project(code)
        require(edges == (publish, poll, reuse, poll), "wrong projected handoff")
        yield code, edges


def controls(source):
    mutations = (
        source.replace(b"counter.load(Ordering::Acquire)", b"counter.load(Ordering::Relaxed)", 1),
        source.replace(b"ready.store(i + 1, Ordering::Release)", b"ready.store(i + 1, Ordering::Relaxed)", 1),
        source.replace(b"free.store(i + 1, Ordering::Release)", b"free.store(i + 1, Ordering::Relaxed)", 1),
        source.replace(b"payload.load(Ordering::Relaxed)", b"payload.load(Ordering::Acquire)", 1),
    )
    require(all(mutated != source for mutated in mutations), "ineffective source mutation")
    return mutations


def report(root):
    result = repository_map(root)
    return {"format": result["format"], "path": result["path"], "source": result["source"],
            "orders": result["orders"], "spans": result["spans"],
            "obligations": result["obligations"], "diagnostic_only": True}


if __name__ == "__main__":
    root = Path(sys.argv[1]).absolute() if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]
    print(json.dumps(report(root), sort_keys=True))
