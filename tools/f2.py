"""Call lowering in the existing component replay. The reports are diagnostics."""

from tools import a1, a2, f1, replay
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.incremental import Fact
from tools.repository import require

PROVIDERS = ("remaining", "strict")
NAMES = tuple(f"{p}-{r}" for p in PROVIDERS for r in a2.REVISIONS)


def bind(graph, image):
    """Keep the existing dependency closure and include the exact target in the root."""
    root = graph["distance"]
    target = Fact(canonical(reference("artifact", image)))
    return dict(graph, module=target, distance=Fact(root.value, (*root.edges, ("lowered", "module"))))


def findings(result):
    require(type(result) is dict and set(result) == {"source", "target"}, "missing F2 evidence")
    target = result["target"]
    require(type(target) is dict and set(target) == {"root", "axioms"} and target["root"] == "Replay.compiled"
            and replay.allowed_axioms(target["axioms"]), "wrong F2 target")
    return result["source"], target


def lower(work, execute, checker, callers, system):
    entries = [f"{p}/{name}" for p in PROVIDERS for name in (*a2.CALLERS, "distance")]
    with phase("f2.lower", checker=checker, entries=len(entries)):
        actual = execute("F2Corpus.lean", cwd=work, limit=len(entries) * a1.PAIRS)
        a1.compare(entries, (bytes(callers) + system) * len(PROVIDERS), actual)
        images = f1.images(work, NAMES, "F2")
        require(len(set(images.values())) == len(NAMES), "aliased F2 bindings")
        return images, actual


def recheck(work, images):
    require(f1.images(work, NAMES, "F2") == images, "changed F2 modules")


def mutations(images):
    """Keep both source terms intact, including in the equivalent-order control."""
    original = images["remaining-v1"]
    for old, new in ((b"call 2\n", b"call 1\n"), (b"load 2\nload 3\n", b"load 3\nload 2\n"),
                     (b"load 1\nload 0\ntail 0\n", b"load 0\nload 1\ntail 0\n")):
        require(original.count(old) == 1, "ambiguous F2 control")
        yield original.replace(old, new)
    yield images["strict-v1"]
    yield images["remaining-v2"]
