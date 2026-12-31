"""Compose checked A2 call terms and an existing credit proof in a fresh kernel."""

from hashlib import sha256

from tools import a1, a2, f2, native, r0, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.incremental import Fact
from tools.repository import require

ROOTS = ("distance",)
MODULES = ("A3Composition", "A3Distance", "F2", "F2Artifact", "A3Integration", "A3Replay")


class SystemParser(a2.DirectCalls):
    symbols = (*a2.CALLERS, "credit")

    def unit(self, entry):
        mapping = super().unit(entry)
        require(entry == "distance" and mapping["parameters"] == ["x", "y"] and
                [name for name, _ in mapping["bindings"]] == ["above", "below"], "wrong system bindings")
        steps = [call for _, call in mapping["bindings"]] + [mapping["result"]]
        require([(call[0], *call[-2:]) for call in steps] ==
                [("available", 0, 1), ("shortfall", 0, 1), ("credit", 2, 3)], "wrong system call edges")
        return mapping


def inventory(root):
    folder = root / "profiles/a3"
    path = folder / "distance.rs"
    require(folder.resolve() == folder and list(folder.iterdir()) == [path], "unexpected A3 scope")
    data = storage.read_regular(path, r0.MAX_SOURCE, "A3 source")
    return data, SystemParser(data).unit("distance")


def dependencies(checker, calls, top, credit, provider, source, proof, revision):
    graph = a2.dependencies(checker, calls, provider, source, proof, revision)
    data, packet = credit
    graph["credit"] = Fact(canonical(dict(source=reference("source", data), proof=sha256(packet).hexdigest())))
    graph["exactSum"] = Fact(canonical(dict(checker=checker, refinement="A3.creditRefines")),
                             (("offered", "credit"),))
    graph["distance"] = Fact(canonical(dict(profile="A3/v1", mapping=top, wiring="A3.routes")),
                             (("above", "available"), ("below", "shortfall"), ("finish", "exactSum")))
    return graph


def findings(result, provider, revision):
    require(type(result) is dict and set(result) == {"calls", "root", "creditAxioms", "axioms"}
            and result["root"] == "Replay.distance" and replay.allowed_axioms(result["creditAxioms"])
            and replay.allowed_axioms(result["axioms"]), "unrecognized A3 proof inventory")
    a2.findings(result["calls"], dict(provider=provider, revision=revision, callers=list(a2.CALLERS)))
    return {"distance": canonical(result)}


def reroute(image):
    """Keep the caller slots fixed and change only the last import."""
    tail = b"load 2\nload 3\ntail 3\n"
    require(image.endswith(tail) and image.count(tail) == 1, "ambiguous distance import")
    return image[:-len(tail)] + tail.replace(b"tail 3", b"tail 0")


def integration(result, provider, revision, original, changed):
    require(type(result) is dict and set(result) == {"source", "target", "integration"},
            "missing integration evidence")
    row = result["integration"]
    require(type(row) is dict and set(row) ==
            {"provider", "revision", "root", "localRoot", "witness", "localAxioms", "axioms"}
            and row["provider"] == provider and row["revision"] == revision
            and row["root"] == "Replay.integration" and row["localRoot"] == "Replay.locals"
            and replay.allowed_axioms(row["localAxioms"]) and replay.allowed_axioms(row["axioms"]),
            "wrong composition proof or binding")
    require(changed == reroute(original) and canonical(row["witness"]) == canonical([2, 254, 0, 252, 0, 252]),
            "wrong composition counterexample or image")
    x, y, a, b, actual, expected = row["witness"]
    require([a, b] == [max(0, x - y), max(0, y - x)] and a + b <= 255
            and actual == max(0, a - b) and actual != expected == abs(x - y) == a + b,
            "unreachable composition counterexample")
    source, target = f2.findings(dict(source=result["source"], target=result["target"]))
    findings(source, provider, revision)
    required = {"locals", "edge", "distance"}
    report = dict(row, changed=reference("artifact", changed), restored=reference("artifact", original),
                  edge=dict(offered="A2.v1", required="A3.exactSum", status="refuted"),
                  counterexample=dict(inputs=[x, y], intermediate=[a, b], actual=actual, expected=expected),
                  local_only=replay.summarize(required, {"locals"}, set(), {"open"}),
                  composed=replay.summarize(required, {"locals"}, {"edge", "distance"}, set()),
                  recovery=dict(provider="credit", edge="A3.creditRefines", distance="proved"),
                  wrapping=dict(exactSum="proved", full_credit="refuted"))
    return source, target, report


def exercise(work, stage, build, isolated, execute, run, parent, calls, providers, caller_corpus):
    source, top = inventory(native.ROOT)
    path = work / "distance.rs"
    path.write_bytes(source)
    for module in MODULES[:-1]:
        build(module)
    stage(MODULES[-1])
    stage("F2Corpus")
    modules = (*MODULES, "F1", "F1Artifact", "F2Corpus")
    inputs = {f"lean/{module}.lean": (work / f"{module}.lean").read_bytes() for module in modules}
    for key in ("tools/a3.py", "tools/f1.py", "tools/f2.py", "tools/proof_coverage.py",
                "tools/composition_coverage.py"):
        inputs[key] = (native.ROOT / key).read_bytes()
    checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
    credit = providers["credit"]
    audits, targets, comparisons = {}, {}, {}
    expected = bytes(abs(x - y) for x in range(256) for y in range(256))
    artifacts, corpus = f2.lower(work, execute, checker, caller_corpus, expected)
    candidate = work / "module.ir"
    alternative = work / "candidate.ir"

    def plan(name, data, proof, revision):
        graph = dependencies(checker, calls, top, credit, name, data, proof, revision)
        image = artifacts[f"{name}-{revision}"]
        bound = f2.bind(graph, image)
        root = bound["distance"]
        changed = Fact(canonical(reference("artifact", reroute(image))))
        return dict(bound, candidate=changed,
                    distance=Fact(root.value, (*root.edges, ("comparison", "candidate"))))

    def check(provider, revision, selected, data, proof, *, finish=credit[1], image=None,
              changed=None, rejection=None):
        require(selected == ROOTS, "incomplete A3 root selection")
        packet = b"[" + proof + (b"," + finish if finish else b"") + b"]"
        require(len(packet) <= native.MAX_PACKET, "oversized A3 packet")
        (work / "provider.rs").write_bytes(data)
        (work / "selection.json").write_bytes(canonical(dict(provider=provider, revision=revision)))
        chosen = artifacts[f"{provider}-{revision}"] if image is None else image
        candidate.write_bytes(chosen)
        other = reroute(artifacts[f"{provider}-{revision}"]) if changed is None else changed
        alternative.write_bytes(other)
        result = a1.replay_packet(work, isolated, "A3Replay.lean", packet, rejection)
        if rejection is None:
            source_row, target, comparison = integration(result, provider, revision, chosen, other)
            require(storage.read_regular(alternative, len(other), "A3 candidate") == other, "changed A3 candidate")
            require(storage.read_regular(candidate, len(chosen), "F2 module") == chosen, "changed F2 module")
            key = f"{provider}/{revision}"
            audits[key] = source_row
            comparisons[key] = comparison
            targets[key] = dict(target, image=reference("artifact", chosen), packet=sha256(packet).hexdigest())
            return {"distance": canonical(result)}

    changes = (*a2.CHANGES[:-1], ("original_v2", "remaining", "v2"), a2.CHANGES[-1])
    with phase("a3.replay", checker=checker, bindings=4) as details:
        traces = a2.compare_bindings(ROOTS, providers, plan, check, changes)
        details["artifacts"] = {key: dict(image=row["image"]["sha256"], packet=row["packet"])
                                for key, row in targets.items()}
        args = ("remaining", "v1", ROOTS, *providers["remaining"])
        check(*args, finish=b"", rejection="wrong A3 proof count")
        check(*args, finish=providers["remaining"][1], rejection="A3 credit proof failed")
        try:
            # Preserve all local proofs but replace a single edge in the actual source.
            path.write_bytes(source.replace(b"credit(above, below)", b"credit(above, above)"))
            check(*args, rejection="A3 system proof failed")
        finally:
            path.write_bytes(source)
    with phase("a3.integration", checker=checker, controls=3):
        check(*args)
        for replacement in (artifacts["remaining-v1"], reroute(artifacts["strict-v1"]),
                            reroute(artifacts["remaining-v2"])):
            check(*args, changed=replacement, rejection="A3 candidate: kernel rejected proof")
    with phase("f2.mutations", checker=checker):
        for changed in f2.mutations(artifacts):
            check(*args, image=changed, rejection="F2 image: kernel rejected proof")
    build("A3Tests")
    build("F2Tests")
    from tools import relay_contracts
    relay_contracts.exercise(work, stage, build, isolated, execute, run, checker, providers)
    f2.recheck(work, artifacts)
    imports = tuple(line for name in SystemParser.symbols for line in
                    (f'#[path = "{name}.rs"] mod component_{name};', f"use component_{name}::{name};"))
    for provider in ("remaining", "strict"):
        a1.rust_corpus(run, work, ROOTS, expected, imports=(*a2.rust_binding(provider), *imports))
    require(inventory(native.ROOT) == (source, top) and
            storage.read_regular(path, r0.MAX_SOURCE, "A3 source") == source, "A3 source changed")
    for name, data in inputs.items():
        require(storage.read_regular(native.ROOT / name, len(data), "A3 checker") == data, "A3 checker changed")
    require(set(audits) == {f"{name}/{revision}" for _, name, revision in changes}, "missing A3 audit")
    require(set(audits) == set(targets), "incomplete F2 audits")
    require(set(comparisons) == set(audits), "incomplete integration comparisons")
    from tools import composition_coverage, proof_coverage
    proof_coverage.exercise_callers(checker, calls, providers, audits)
    composition_coverage.exercise(checker, calls, providers, artifacts, audits, targets, comparisons)
    return (dict(root="Replay.distance", checker=checker, observations=traces, audits=audits, integration=comparisons),
            dict(profile="F2/v1", checker=checker, corpus=sha256(corpus).hexdigest(),
                 pairs=len(corpus), audits=targets))
