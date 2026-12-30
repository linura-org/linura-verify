"""F1/v1 offline compiler experiment. No evidence or release authority."""

from hashlib import sha256

from tools import a1, native, replay, storage
from tools.benchmark import phase
from tools.evidence import MAX_RECORD, canonical, reference
from tools.repository import require

MODULES = ("F1", "F1Artifact", "F1Corpus", "F1Replay")


def findings(report, rows):
    """Only process a fresh successful replay with the same ordered source inventory."""
    require(type(report) is dict and set(report) == {"entries", "controls", "wrappingAxioms"}
            and replay.allowed_axioms(report["wrappingAxioms"]), "wrong F1 report")
    require(any(row["entry"] == "credit" for row in rows), "missing F1 saturation proof")
    entries = report["entries"]
    require(type(entries) is list and len(entries) == len(rows) > 0, "wrong F1 scope")
    for entry, row in zip(entries, rows, strict=True):
        require(type(entry) is dict and set(entry) == {"source", "axioms"}
                and canonical(entry["source"]) == canonical(row)
                and replay.allowed_axioms(entry["axioms"]), "wrong F1 source or proof")
    controls = report["controls"]
    require(type(controls) is list and len(controls) == 2, "missing F1 controls")
    for control, target in zip(controls, ("F1.wrapping", "F1.hoisted"), strict=True):
        require(type(control) is dict and set(control) == {"target", "rejection", "axioms"}
                and control["target"] == target and control["rejection"] == "kernel rejected proof"
                and replay.allowed_axioms(control["axioms"]), "wrong F1 counterexample or rejection")

    # Independent requests over the same two successful local proofs.
    # A rejected proof alone supplies no evidence of the negated relation.
    local = {"credit", "wrapping"}
    required = local | {"preserves"}
    outcomes = dict(open=replay.summarize(required, local, set(), {"open"}),
                    rejected=replay.summarize(required, local, set(), {"invalid"}),
                    witness=replay.summarize(required, local, {"preserves"}, set()))
    require(outcomes == dict(open="INCONCLUSIVE", rejected="INVALID", witness="REFUTED"),
            "wrong F1 bridge classification")
    return outcomes


def images(work, names, profile="F1"):
    paths = {name: work / f"{name}.{profile.lower()}" for name in names}
    require(set(work.glob(f"*.{profile.lower()}")) == set(paths.values()), f"wrong {profile} artifact scope")
    return {name: storage.read_regular(path, MAX_RECORD, f"{profile} image") for name, path in paths.items()}


def exercise(work, stage, build, isolated, execute, models, corpus, packet, rows, subject):
    for module in MODULES[:2]:
        build(module)
    for module in MODULES[2:]:
        stage(module)
    inputs = {f"lean/{name}.lean": (work / f"{name}.lean").read_bytes() for name in MODULES}
    inputs["tools/f1.py"] = (native.ROOT / "tools/f1.py").read_bytes()
    checker = replay.identity(dict(inputs, parent=subject.encode("ascii")))
    scope = dict(checker=checker, entries=len(models), subject=subject, packet=sha256(packet).hexdigest())
    with phase("f1.lower", **scope) as detail:
        actual = execute("F1Corpus.lean", cwd=work, limit=len(models) * a1.PAIRS)
        a1.compare(models, corpus, actual)
        artifacts = images(work, models)
        scope["stack"] = replay.identity(artifacts)
        detail.update(stack=scope["stack"])

    build("F1Tests")
    with phase("f1.replay", **scope):
        image = artifacts["credit"]
        changed = image.replace(b"add.checked\n", b"add.wrap\n", 1)
        require(changed != image, "unchanged F1 control")
        path = work / "credit.f1"
        try:
            path.write_bytes(changed)
            a1.replay_packet(work, isolated, "F1Replay.lean", packet, "F1 image credit: kernel rejected proof")
        finally:
            path.write_bytes(image)
        report = a1.replay_packet(work, isolated, "F1Replay.lean", packet)
        outcomes = findings(report, rows)
    require(images(work, models) == artifacts, "changed F1 artifacts")
    for key, original in inputs.items():
        path = native.ROOT / key
        require(path.is_file() and path.resolve() == path and path.read_bytes() == original,
                f"F1 checker changed: {key}")
    return dict(profile="F1/v1", checker=checker, subject=subject, packet=sha256(packet).hexdigest(),
                corpus=sha256(actual).hexdigest(), pairs=len(models) * a1.PAIRS, report=report,
                controls=outcomes, artifacts={k: reference("artifact", v) for k, v in artifacts.items()})
