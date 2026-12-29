"""Compose checked A2 call terms and an existing credit proof in a fresh kernel."""

from hashlib import sha256

from tools import a1, a2, native, r0, replay, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.incremental import Fact
from tools.repository import require

ROOTS = ("distance",)
MODULES = ("A3Composition", "A3Distance", "A3Replay")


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


def exercise(work, stage, build, isolated, run, parent, calls, providers):
    source, top = inventory(native.ROOT)
    path = work / "distance.rs"
    path.write_bytes(source)
    for module in MODULES[:-1]:
        build(module)
    stage(MODULES[-1])
    inputs = {f"lean/{module}.lean": (work / f"{module}.lean").read_bytes() for module in MODULES}
    inputs["tools/a3.py"] = (native.ROOT / "tools/a3.py").read_bytes()
    checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
    credit = providers["credit"]
    audits = {}

    def plan(*args):
        return dependencies(checker, calls, top, credit, *args)

    def check(provider, revision, selected, data, proof, *, finish=credit[1], rejection=None):
        require(selected == ROOTS, "incomplete A3 root selection")
        packet = b"[" + proof + (b"," + finish if finish else b"") + b"]"
        require(len(packet) <= native.MAX_PACKET, "oversized A3 packet")
        (work / "provider.rs").write_bytes(data)
        (work / "selection.json").write_bytes(canonical(dict(provider=provider, revision=revision)))
        result = a1.replay_packet(work, isolated, "A3Replay.lean", packet, rejection)
        if rejection is None:
            rows = findings(result, provider, revision)
            audits[f"{provider}/{revision}"] = result
            return rows

    changes = (*a2.CHANGES[:-1], ("original_v2", "remaining", "v2"), a2.CHANGES[-1])
    with phase("a3.replay", checker=checker, bindings=4):
        traces = a2.compare_bindings(ROOTS, providers, plan, check, changes)
        args = ("remaining", "v1", ROOTS, *providers["remaining"])
        check(*args, finish=b"", rejection="wrong A3 proof count")
        check(*args, finish=providers["remaining"][1], rejection="A3 credit proof failed")
        try:
            # Preserve all local proofs but replace a single edge in the actual source.
            path.write_bytes(source.replace(b"credit(above, below)", b"credit(above, above)"))
            check(*args, rejection="A3 system proof failed")
        finally:
            path.write_bytes(source)
    build("A3Tests")

    expected = bytes(abs(x - y) for x in range(256) for y in range(256))
    imports = tuple(line for name in SystemParser.symbols for line in
                    (f'#[path = "{name}.rs"] mod component_{name};', f"use component_{name}::{name};"))
    for provider in ("remaining", "strict"):
        a1.rust_corpus(run, work, ROOTS, expected, imports=(*a2.rust_binding(provider), *imports))
    require(inventory(native.ROOT) == (source, top) and
            storage.read_regular(path, r0.MAX_SOURCE, "A3 source") == source, "A3 source changed")
    for name, data in inputs.items():
        require(storage.read_regular(native.ROOT / name, len(data), "A3 checker") == data, "A3 checker changed")
    require(set(audits) == {f"{name}/{revision}" for _, name, revision in changes}, "missing A3 audit")
    return dict(root="Replay.distance", checker=checker, observations=traces, audits=audits)
