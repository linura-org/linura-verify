"""A3 contracts on multi-hop F2 tables. No local report can close a system goal."""

from hashlib import sha256
import json

from tools import a1, f1, measurement_scope, native, r0, replay, storage
from tools.benchmark import phase
from tools.evidence import reference
from tools.repository import require

MODULES = ("Relay", "RelayGraph", "RelayTests", "RelayCorpus", "RelayReplay")
LEAVES = ("remaining", "strict", "credit")
IMAGES = ("original", "alternate", "broken")
EXPORTS = ("minimum", "maximum", "spread", "alternate", "broken_maximum", "broken_spread")
RUST = "profiles/composition/relay.rs"
PHASES = ("relay.corpus", "relay.controls", "relay.replay")


def oracle():
    entries = [bytearray() for _ in EXPORTS]
    for x in range(256):
        for y in range(256):
            lo, hi = min(x, y), max(x, y)
            wrong = max(y - max(x - y, 0), 0)
            values = (lo, hi, hi - lo, hi - lo, wrong, max(wrong - lo, 0))
            for out, value in zip(entries, values, strict=True):
                out.append(value)
    return b"".join(entries)


def check_images(images):
    require(set(images) == set(IMAGES), "wrong relay inventory")
    baseline = images["original"]
    require(baseline.startswith(b"Relay/v1\n"), "invalid relay header")
    # Change one call in the external entry or in the intermediate maximum.
    for name, old, new in (("alternate", b"load 2\nload 3\ntail 0\n", b"load 2\nload 3\ntail 1\n"),
                           ("broken", b"load 1\nload 2\ntail 2\n", b"load 1\nload 2\ntail 1\n")):
        require(baseline.count(old) == 1 and images[name] == baseline.replace(old, new),
                "incorrect relay substitution")


def audit(row, actual):
    require(type(row) is dict and set(row) == {"root", "providers", "axioms"} and row["root"] == "Replay.relay"
            and replay.allowed_axioms(row["providers"]) and replay.allowed_axioms(row["axioms"]),
            "wrong relay proof inventory")
    require(len(actual) == a1.PAIRS * len(EXPORTS), "incomplete relay observations")
    values = actual[8 * 256 + 5::a1.PAIRS]
    require(values == bytes((5, 8, 3, 3, 2, 0)), "wrong relay witness")
    return dict(inputs=[8, 5], intermediate=[5, 3], minimum=values[0], maximum=values[1],
                changed_maximum=values[4], actual=values[5], expected=values[2])


def validate(observed):
    measurement_scope.linked(observed, ("a3.replay", "a3.integration"), digests=("checker",))
    measurement_scope.linked(observed, PHASES,
                             digests=("parent", "checker", "packet", "images", "expected"), counts=("pairs",))
    scope = observed[PHASES[0]]
    require(scope["pairs"] == a1.PAIRS * len(EXPORTS) and scope["parent"] != scope["checker"]
            and scope["parent"] == observed["a3.replay"]["checker"],
            "inconsistent relay measurement")


def exercise(work, stage, build, isolated, execute, run, parent, providers):
    for name in MODULES[:3]:
        build(name)
    corpus = stage("RelayCorpus")
    worker = stage("RelayReplay")
    inputs = {f"lean/{m}.lean": (work / f"{m}.lean").read_bytes() for m in MODULES}
    inputs["tools/relay_contracts.py"] = (native.ROOT / "tools/relay_contracts.py").read_bytes()
    inputs[RUST] = storage.read_regular(native.ROOT / RUST, r0.MAX_SOURCE, "relay fixture")
    checker = replay.identity(dict(inputs, parent=parent.encode("ascii")))
    (work / "relay.rs").write_bytes(inputs[RUST])
    proofs = [providers[name][1] for name in LEAVES]
    packet = b"[" + b",".join(proofs) + b"]"
    require(0 < len(packet) <= native.MAX_PACKET, "oversized relay terms")
    for name in LEAVES:
        require((work / f"{name}.rs").read_bytes() == providers[name][0], "relay source changed")
    expected = oracle()
    scope = dict(parent=parent, checker=checker, packet=sha256(packet).hexdigest(),
                 expected=sha256(expected).hexdigest(), pairs=len(expected))
    with phase("relay.corpus", **scope) as details:
        actual = execute(corpus, cwd=work, limit=len(expected))
        a1.compare(EXPORTS, expected, actual)
        images = f1.images(work, IMAGES, "relay")
        check_images(images)
        scope["images"] = details["images"] = replay.identity(images)
        imports = ["#![forbid(unsafe_code)]", "use std::io::Write;", "mod relay;"]
        for name in LEAVES:
            imports.extend((f'#[path = "{name}.rs"] mod leaf_{name};', f"use leaf_{name}::{name};"))
        a1.run_corpus(run, work, EXPORTS, expected, imports, [f"relay::{name}" for name in EXPORTS])
    with phase("relay.controls", **scope):
        swapped = b"[" + b",".join((proofs[1], proofs[0], proofs[2])) + b"]"
        a1.replay_packet(work, isolated, worker, swapped, "relay provider failed: remaining")
        # This replacement agrees on every input. It is still a different image.
        original = work / "original.relay"
        try:
            original.write_bytes(images["alternate"])
            a1.replay_packet(work, isolated, worker, packet, "relay system: kernel rejected proof")
        finally:
            original.write_bytes(images["original"])
    with phase("relay.replay", **scope):
        row = a1.replay_packet(work, isolated, worker, packet)
        witness = audit(row, actual)
    require(f1.images(work, IMAGES, "relay") == images and (work / "relay.rs").read_bytes() == inputs[RUST]
            and all((native.ROOT / name).read_bytes() == data for name, data in inputs.items()), "relay input changed")
    result = dict(scope, report=row, counterexample=witness,
                  artifacts={name: reference("artifact", data) for name, data in images.items()})
    print("Relay contracts " + json.dumps(result, sort_keys=True), flush=True)
