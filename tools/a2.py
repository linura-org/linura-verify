"""Offline A2 direct calls. No public admission or stored decision reuse."""

import json
from hashlib import sha256

from tools import a1, native, r0, replay, repository, storage
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.incremental import Fact, Trial
from tools.repository import require

CALLERS = ("available", "shortfall")
PROVIDERS = ("remaining", "strict", "credit")
REVISIONS = ("v1", "v2")


class CallParser(r0.Parser):
    """One resolved tail call. Keep R0's parameter declarations and use spans."""

    def expression_tree(self):
        self.take("crate")
        self.take(":")
        self.take(":")
        name, start, end = self.take("adjust")
        self.take("(")
        args = []
        for i in range(2):
            if i:
                self.take(",")
            if self.word not in self.declarations or self.word == self.entry[0]:
                self.fail("expected a parameter", "UNSUPPORTED")
            args.append(self.atom(1)[1])
        self.take(")")
        return [name, start, end, *args]

    def unit(self, entry):
        mapping = super().unit(entry)
        require(not mapping["bindings"] and mapping["parameters"] == ["x", "y"], "unsupported A2 signature")
        return mapping


def inventory(root):
    folder = root / "profiles/a2"
    names = (*CALLERS, "strict")
    require(folder.resolve() == folder and {f.name for f in folder.iterdir()} == {s + ".rs" for s in names},
            "unexpected A2 scope")
    sources = {k: storage.read_regular(folder / (k + ".rs"), r0.MAX_SOURCE, "A2 source") for k in names}
    r0.Parser(sources["strict"]).unit("strict")
    calls = {k: CallParser(sources[k]).unit(k) for k in CALLERS}
    return sources, calls


def dependencies(checker, calls, provider, source, packet, revision):
    require(provider in PROVIDERS and revision in REVISIONS and tuple(calls) == CALLERS, "wrong A2 scope")
    contract = reference("contract", canonical(dict(profile="A2/v1", name="adjust", revision=revision,
                                                     definitions=checker)))
    binding = dict(name=provider, source=reference("source", source), proof=sha256(packet).hexdigest())
    facts = {"adjust": Fact(canonical(contract)),
             "provider": Fact(canonical(binding), (("implements", "adjust"),))}
    for name, call in calls.items():
        facts[name] = Fact(canonical(call), (("requires", "adjust"), ("calls", "provider")))
    return facts


def findings(result, request):
    names = request["callers"]
    require(names and names == [name for name in CALLERS if name in names], "invalid A2 selection")
    require(type(result) is dict and set(result) == {"provider", "revision", "localAxioms", "importAxioms", "callers"}
            and result["provider"] == request["provider"] and result["revision"] == request["revision"]
            and all(replay.allowed_axioms(result[k]) for k in ("localAxioms", "importAxioms"))
            and type(result["callers"]) is list and len(result["callers"]) == len(names) > 0,
            "wrong A2 replay scope")
    rows = {}
    for name, row in zip(names, result["callers"], strict=True):
        require(type(row) is dict and set(row) == {"entry", "axioms"} and row["entry"] == name
                and replay.allowed_axioms(row["axioms"]), "wrong A2 caller")
        rows[name] = canonical(dict(result, callers=[row]))
    return rows


def replay_calls(work, isolated, provider, revision, selected, source, packet, rejection=None):
    require(0 < len(packet) <= native.MAX_PACKET, "A2 packet size")
    request = dict(provider=provider, revision=revision, callers=list(selected))
    (work / "provider.rs").write_bytes(source)
    (work / "selection.json").write_bytes(canonical(request))
    result = a1.replay_packet(work, isolated, "A2Replay.lean", packet, rejection)
    if rejection is None:
        return findings(result, request)


def differential(checker, calls, providers, evaluate):
    """Only the two caller roots can be reused. Each includes its entire provider proof."""
    trial = Trial()
    observations = {}
    for case, name, revision in (("initial", "remaining", "v1"), ("unchanged", "remaining", "v1"),
                                 ("replacement", "strict", "v1"), ("definition", "strict", "v2"),
                                 ("restore", "remaining", "v1")):
        source, packet = providers[name]
        graph = dependencies(checker, calls, name, source, packet, revision)
        subject = replay.identity({key: canonical([fact.value.hex(), fact.edges]) for key, fact in graph.items()})

        def check(selected, prior):
            if selected:
                prior.update(evaluate(name, revision, selected, source, packet))
            return prior, canonical(dict(subject=subject, rows={k: json.loads(v) for k, v in prior.items()}))

        trace = trial.compare(graph, frozenset(CALLERS), check)
        cached = case == "unchanged"
        require(trace["rechecked"] == ([] if cached else list(CALLERS))
                and trace["reused"] == (list(CALLERS) if cached else []) and not trace["refused"],
                "unexpected A2 invalidation")
        observations[case] = trace
    baseline = observations["initial"]["observation"]
    require(baseline == observations["restore"]["observation"] == observations["unchanged"]["observation"]
            and len({row["observation"] for row in observations.values()}) == 3, "A2 observation mismatch")
    return observations


def exercise(compiler, root, out, run, work, packet, models, inputs, version, corpus):
    sources, calls = inventory(native.ROOT)
    stage, build, isolated, _ = native.lean_tools(compiler, root / "lean", work)
    build("A2Contracts")
    stage("A2Replay")
    for name, data in sources.items():
        (work / f"{name}.rs").write_bytes(data)
    context = dict(inputs)
    for name in ("A2Contracts", "A2Replay"):
        context[f"lean/{name}.lean"] = (work / f"{name}.lean").read_bytes()
    for path in ("tools/a2.py", "tools/incremental.py"):
        context[path] = (native.ROOT / path).read_bytes()
    checker = replay.identity(dict(context, configuration=canonical([version, native.HOST, "2024", [0, 3], True])))
    terms = json.loads(packet, object_pairs_hook=repository.unique_object)
    providers = {k: ((work / f"{k}.rs").read_bytes(),
                     json.dumps(terms[list(models).index(k)], separators=(",", ":"), ensure_ascii=False).encode())
                 for k in native.ENTRIES}
    with phase("a2.produce", checker=checker):
        extra = a1.produce(compiler, root, out, modules=(*a1.BASE, "SourceClaims", "A2Contracts"),
                           proofs=("A2Proofs",), exporter="A2Export")
    providers["strict"] = (sources["strict"], extra)

    def check(*args):
        return replay_calls(work, isolated, *args)

    with phase("a2.replay", checker=checker, callers=len(calls)):
        results = differential(checker, calls, providers, check)
        check("credit", "v1", CALLERS, *providers["credit"], "A2 incompatible provider")
        check("strict", "v1", CALLERS, sources["strict"], providers["remaining"][1], "A2 provider proof failed")
        path = work / "shortfall.rs"
        try:
            path.write_bytes(sources["shortfall"].replace(b"(y, x)", b"(x, y)"))
            check("remaining", "v1", CALLERS, *providers["remaining"], "A2 caller proof failed: shortfall")
        finally:
            path.write_bytes(sources["shortfall"])

    # The approved A1 corpus supplies the full-domain reference for both implementations.
    start = list(models).index("remaining") * a1.PAIRS
    table = corpus[start:start + a1.PAIRS]
    expected = bytearray()
    for call in calls.values():
        left, right = call["result"][-2:]
        for x in range(256):
            for y in range(256):
                args = (x, y)
                expected.append(table[256 * args[left] + args[right]])
    for provider in ("remaining", "strict"):
        imports = (f'#[path = "{provider}.rs"] mod implementation;', f"use implementation::{provider} as adjust;")
        a1.rust_corpus(run, work, calls, expected, imports=imports)
    require(inventory(native.ROOT) == (sources, calls), "A2 inventory changed")
    for name, data in {**sources, **{k: v[0] for k, v in providers.items()}}.items():
        require(storage.read_regular(work / f"{name}.rs", r0.MAX_SOURCE, "A2 source") == data,
                "A2 staged source changed")
    for name, path in a1.requested(native.ROOT).items():
        if name in providers:
            require(storage.read_regular(path, r0.MAX_SOURCE, "A2 provider") == providers[name][0],
                    "A2 provider changed")
    for key, original in context.items():
        require(storage.read_regular(native.ROOT / key, len(original), "A2 checker") == original,
                "A2 checker changed")
    print("A2 replay " + json.dumps(results, sort_keys=True), flush=True)
