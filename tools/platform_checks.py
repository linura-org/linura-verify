"""S4 diagnostics for a CPU-only G1 profile. Never authorize a release or a device action."""

from tools import native, release_coverage, replay, storage, trust, workgroup
from tools.benchmark import comparable, phase
from tools.evidence import canonical
from tools.repository import require

PHASES = ("s4.g1_check", "s4.g1_use", "s4.g1_cold")
MODULES = ("Workgroup", "LaunchUse", "LaunchReplay")
FILES = (*(f"lean/{name}.lean" for name in MODULES), "tools/isolate.py",
         "tools/workgroup.py", "tools/platform_checks.py")
WIDTHS = (2, 3)


def inputs(root):
    sources = {}
    for name in FILES:
        path = (root if name.startswith("lean/") else native.ROOT) / name
        data = storage.read_regular(path, native.MAX_PACKET, name)
        require(0 < len(data) <= native.MAX_PACKET, "bad G1 checker input")
        sources[name] = data
    return sources


def matrix(checker):
    """Keep every case and release gate open for each specific simulation."""
    inventory, pending = release_coverage.inventory()
    scopes, requests = {}, []
    for width in WIDTHS:
        launch = workgroup.launch([10, 11, 12, 13], width, pad=41, spare=2)
        events = workgroup.schedule(launch)
        config = dict(launch=launch, events=events, action="simulate")
        context = dict(profile="G1", target="cpu-simulation", checker=checker, toolchain=native.lean_pin()[:2],
                       configuration=trust.digest(canonical(config)), slots=launch["slots"], inventory=inventory)
        scope = trust.digest(canonical(context))
        require(scope not in scopes, "duplicate G1 scope")
        scopes[scope] = dict(context=context, pending=list(pending), qualification="INCONCLUSIVE")
        requests.append(dict(config, scope=scope))
    return scopes, requests


def results(request):
    status, values = workgroup.reference(request["launch"], request["events"])
    return values if status == "ok" else None


def current(request, snapshot):
    slots = snapshot["available"]
    return (request["action"] == "simulate" and snapshot["scope"] == request["scope"]
            and snapshot["epoch"] > 0 and snapshot["issued"] <= snapshot["now"] < snapshot["expires"]
            and workgroup.valid_nat(slots) and slots >= request["launch"]["slots"])


def inspect(trial):
    """Compute both observations independently from the checked and current inputs."""
    a, r = trial["approved"], trial["request"]
    b, c = trial["checked"], trial["current"]
    first = results(a) if current(a, b) else None
    if (first is None or canonical(a) != canonical(r) or b["epoch"] != c["epoch"]
            or b["issued"] > c["issued"] or b["now"] > c["now"] or not current(r, c)):
        return [first, None]
    return [first, results(r)]


def controls(requests):
    for r in requests:
        width = r["launch"]["width"]
        before = dict(scope=r["scope"], epoch=7, now=10, issued=9, expires=20, available=3)
        after = dict(before, now=11, issued=11)
        trial = dict(approved=r, request=r, checked=before, current=after)
        yield "stable", trial
        yield "two-slots", dict(trial, current=dict(after, available=2))
        yield "just-enough", dict(trial, current=dict(after, available=width))
        for name, changes in (
                ("one-short", dict(available=width-1)), ("absent", dict(available=None)),
                ("expired", dict(now=20)), ("future", dict(issued=12)),
                ("clock-rollback", dict(now=9, issued=9)), ("older-sample", dict(issued=8)),
                ("wrong-scope", dict(scope="other")), ("rotated", dict(epoch=8)),
                ("old-epoch", dict(epoch=6))):
            yield name, dict(trial, current=dict(after, **changes))
        yield "no-start", dict(trial, checked=dict(before, available=None))
        yield "revalidate", dict(trial, checked=dict(before, epoch=8), current=dict(after, epoch=8))
        deploy = dict(r, action="deploy")
        yield "action", dict(trial, request=deploy)
        yield "forbidden", dict(trial, approved=deploy, request=deploy)
        yield "uninitialized", dict(trial, checked=dict(before, epoch=0), current=dict(after, epoch=0))
        yield "different-input", dict(trial, request=dict(r, launch=dict(r["launch"], input=[10, 21, 12, 13])))
        # Both event orders satisfy G1 and return the same values.
        other = dict(r, events=workgroup.schedule(r["launch"], interleaved=True))
        require(other != r and results(other) == results(r), "ineffective G1 schedule control")
        yield "different-schedule", dict(trial, request=other)
        broken = dict(r, events=r["events"][:-1])
        yield "incomplete", dict(trial, approved=broken, request=broken)


def corpus(checker):
    scopes, requests = matrix(checker)
    labels, trials = zip(*controls(requests))
    baseline = [results(r) for r in requests]
    require(all(row is not None for row in baseline), "missing initial G1 simulation")
    observed = [inspect(t) for t in trials]
    for label, trial, (before, after) in zip(labels, trials, observed, strict=True):
        smaller = trial["approved"]["launch"]["slots"] == 2
        allowed = label in {"stable", "just-enough", "revalidate"} or (label == "two-slots" and smaller)
        require((before is None) == (label in {"no-start", "incomplete", "forbidden", "uninitialized"})
                and after == (before if allowed else None), "ineffective G1 premise control")
    # No snapshot or prior answer in either historical replay. Reverse the second batch.
    batches = [(dict(history=requests, trials=[]), [baseline, []]),
               (dict(history=[], trials=trials), [[], observed]),
               (dict(history=requests[::-1], trials=[]), [baseline[::-1], []])]
    details = dict(checker=checker, scopes=scopes, controls=len(trials), denied=sum(r[1] is None for r in observed),
                   corpus=trust.digest(canonical([labels, batches])))
    return details, batches


def run_batch(compiler, root, work, sources, batch):
    work.mkdir()
    stage, build, isolated, _ = native.lean_tools(compiler, root / "lean", work)
    for name in MODULES[:-1]:
        build(name)
    driver = stage(MODULES[-1])
    data, expected = map(canonical, batch)
    require(max(len(data), len(expected)) <= native.MAX_PACKET, "oversized G1 trial")
    path, result = work / "requests.json", work / "answers.json"
    path.write_bytes(data)
    result.touch(exist_ok=False)
    isolated(driver)
    require(storage.read_regular(result, len(expected), "G1 answers") == expected, "G1 replay disagreement")
    require(path.read_bytes() == data and all((work / f"{m}.lean").read_bytes() == sources[f"lean/{m}.lean"]
                                               for m in MODULES), "changed G1 replay inputs")


def exercise(compiler, root, work):
    sources = inputs(root)
    details, batches = corpus(replay.identity(sources))
    for name, batch in zip(PHASES, batches, strict=True):
        with phase(name, **details):
            run_batch(compiler, root, work / name, sources, batch)
    require(inputs(root) == inputs(native.ROOT) == sources, "G1 checker drift")
    print(f"S4 G1 matched {details['controls']} use controls. Both CPU simulations replayed offline. "
          "Qualification remains open.", flush=True)


def validate(observed):
    expected, _ = corpus(replay.identity(inputs(native.ROOT)))
    require(all(comparable(observed.get(name)) == comparable(expected) for name in PHASES),
            "missing G1 replay or changed support matrix")
    # Existing public-consumer checks must still run after the withdrawal trial.
    ordered = (*PHASES, "r0.cold", "r0.direct_store", "r0.stored", "r0.evaluate")
    require([key for key in observed if key in ordered] == list(ordered),
            "missing or reordered R0 control after G1 withdrawal")
