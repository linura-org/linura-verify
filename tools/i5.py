"""Authenticate historical A5 source trees and F3 images against consumer pins."""

import re

from tools import a4, a5, evidence, f3, i4, native, object_reader, r0, replay, storage, trust
from tools.evidence import canonical, reference
from tools.repository import require

FORMAT = "linura-verify.implementation/v1"
MODULES = (*native.MODEL_MODULES, "ProofReplay", *f3.MODULES)
EXTRA = ("tools/i5.py", "tools/f3.py", "tools/object_reader.py",
         *(f"lean/{m}.lean" for m in (*f3.MODULES, "A5SourceReplay", "A5Replay")))
INPUTS = (*i4.INPUTS, *EXTRA)
# Preserve the pinned A4 interpretation. Apply the same lexical grammar
# and the ASCII string limit in trust.read_record before retaining a subject.
SOURCE_NAME = re.compile(r"(?:[a-z][a-z0-9_]*/)*[a-z][a-z0-9_]*\.rs")
MAX_NAME = 1024
MAX_DESCRIPTOR = 16384

# Bind the interpretation independently of the two user-selected revision names.
MODEL = ("tools/r0.py", "tools/a2.py", "tools/a4.py", "tools/a5.py", "tools/incremental.py",
         "lean-toolchain", "tools/lean-linux.sha256", "tools/i4.py",
         *(f"lean/{m}.lean" for m in i4.MODULES),
         *(f"lean/{m}.lean" for m in f3.MODULES if m != "A5Check"))


def model():
    return replay.identity({name: (native.ROOT / name).read_bytes() for name in MODEL})


def source_names(files):
    require(type(files) is dict and 0 < len(files) <= a4.MAX_FILES and "lib.rs" in files
            and all(type(name) is str and len(name) <= MAX_NAME and SOURCE_NAME.fullmatch(name)
                    for name in files), "invalid source inventory")


def capture(objects, files, *, image=None):
    """Store immutable candidate bytes. The caller independently reviews and pins each matrix."""
    require(type(files) is dict and 0 < len(files) <= a4.MAX_FILES, "invalid source inventory")
    # Keep one snapshot from validation through publication, including
    # the binding between each reference and its immutable bytes.
    files = files.copy()
    source_names(files)
    require(all(type(v) is bytes and 0 < len(v) <= r0.MAX_SOURCE for v in files.values())
            and sum(map(len, files.values())) <= a4.MAX_CRATE, "invalid source inventory")
    require(image is None or type(image) is bytes and 0 < len(image) <= native.MAX_PACKET, "invalid image")

    sources = {name: reference("source", data) for name, data in files.items()}
    target = reference("artifact", image) if image is not None else None
    profile = f3.PROFILE if target else a5.PROFILE
    data = canonical(dict(format=FORMAT, profile=profile, model=model(), sources=sources, image=target))
    require(len(data) <= MAX_DESCRIPTOR, "oversized implementation record")
    subject = trust.digest(data)

    # Invalid inventories, images and records must leave no store entries.
    # An I/O failure can still leave immutable objects without a descriptor.
    directory = storage.directory(objects, create=True)
    for name, raw in files.items():
        storage.publish(directory / sources[name]["sha256"], raw)
    if target is not None:
        storage.publish(directory / target["sha256"], image)
    storage.publish(directory / subject, data)
    return subject


def descriptor(directory, subject, expected):
    require(trust.identity(subject), "missing implementation digest")
    record = trust.read_record(directory / subject, MAX_DESCRIPTOR, "implementation")
    require(trust.digest(canonical(record)) == subject and set(record) == {"format", "profile", "model", "sources", "image"}
            and record["format"] == FORMAT and record["model"] == expected, "wrong historical implementation")
    require(record["profile"] == (a5.PROFILE if record["image"] is None else f3.PROFILE),
            "profile and artifact disagree")
    sources = record["sources"]
    source_names(sources)

    def validate(ref, kind, limit):
        require(type(ref) is dict and set(ref) == {"kind", "revision", "bytes", "sha256"}
                and ref["kind"] == kind and type(ref["revision"]) is int and ref["revision"] == 1
                and trust.identity(ref["sha256"]) and type(ref["bytes"]) is int and 0 < ref["bytes"] <= limit,
                "invalid implementation reference")

    for ref in sources.values():
        validate(ref, "source", r0.MAX_SOURCE)
    require(sum(r["bytes"] for r in sources.values()) <= a4.MAX_CRATE, "oversized source tree")
    if record["image"] is not None:
        validate(record["image"], "artifact", native.MAX_PACKET)
    return record


def prepare(directory, snapshots, expected):
    """Freeze both complete inventories before any compiler invocation."""
    records, groups, proofs = {}, {}, set()
    require(snapshots[0].get("revision") != snapshots[1].get("revision"), "ambiguous historical revisions")
    for side, snapshot in zip(("before", "after"), snapshots, strict=True):
        for (target, config, entry), row in sorted(i4.inventory(snapshot).items()):
            subject = row["subject"]
            if subject not in records:
                records[subject] = descriptor(directory, subject, expected)
            groups.setdefault((side, target, config, subject), {})[entry] = row
            if row["evidence"] is not None:
                proofs.add(row["evidence"])
    refs = [ref for record in records.values() for ref in record["sources"].values()]
    refs.extend(record["image"] for record in records.values() if record["image"] is not None)
    remaining = evidence.MAX_TOTAL - evidence.check_inventory(refs)
    for digest in sorted(proofs):
        raw = storage.read_regular(directory / digest, min(remaining, evidence.MAX_OBJECT), "historical evidence")
        require(0 < len(raw) <= min(remaining, evidence.MAX_OBJECT) and trust.digest(raw) == digest,
                "wrong historical evidence")
        remaining -= len(raw)
    objects = {}

    def resolve(ref):
        # A digest alone cannot select a cached object of a different kind.
        key = ref["kind"], ref["revision"], ref["bytes"], ref["sha256"]
        if key not in objects:
            objects[key] = object_reader.read_object(directory, ref)
        return objects[key]

    jobs, profiles = [], {}
    for (side, target, config, subject), entries in groups.items():
        record = records[subject]
        files = {k: resolve(v) for k, v in record["sources"].items()}
        plan = a5.extract(files, list(entries))
        require(plan["files"] == record["sources"], "source closure changed")
        for name, entry in entries.items():
            sig = plan["functions"][name]["signature"]
            require((*sig["parameters"], sig["result"]) == i4.signature(entry["contract"]),
                    "contract and historical signature differ")
        artifact = record["image"]
        image = resolve(artifact) if artifact else None
        profile = record["profile"]
        require({"source": a5.PROFILE, "stack": f3.PROFILE}.get(target, profile) == profile
                and profiles.setdefault((target, config), profile) == profile, "changed implementation profile")
        data = canonical(plan["program"])
        require(len(data) <= native.MAX_PACKET, "oversized historical program")
        scope = dict(side=side, target=target, configuration=config, subject=subject, profile=profile,
                     roots=list(entries), graph=trust.digest(canonical(plan)), image=artifact)
        jobs.append((scope, plan["program"], data, image))
    return jobs


def freeze(before, after, *, objects, expect_before, expect_after):
    require(objects is not None and trust.identity(expect_before) and trust.identity(expect_after),
            "two independent matrix pins and a store are required")
    if (i4.revision(before)["digest"], i4.revision(after)["digest"]) != (expect_before, expect_after):
        raise trust.Denied("HISTORY_PIN_MISMATCH")
    expected = model()
    jobs = prepare(storage.directory(objects), (before, after), expected)
    return expected, jobs


def authenticate(before, after, *, objects, expect_before, expect_after, check_conformance=False):
    """Authenticate bytes and replay structural proofs before optional range checks."""
    expected, jobs = freeze(before, after, objects=objects, expect_before=expect_before, expect_after=expect_after)
    inputs, modules = INPUTS, MODULES
    review = None
    if check_conformance:
        try:
            from tools import i6
        except ImportError as exc:
            raise native.MissingPrerequisite("I6 review modules are unavailable") from exc
        inputs, modules = i6.INPUTS, i6.MODULES
        review = i6.Review(before, after)
    with i4.consumer(inputs, modules) as consumer:
        return replay_jobs(consumer, expected, jobs, review)


def replay_jobs(consumer, expected, jobs, review):
    checker, work, stage, isolated = consumer
    require(model() == expected, "historical semantics changed")
    stage("A5SourceReplay")
    stage("A5Replay")
    if review is not None:
        stage("I6Replay")
    audits = []
    for scope, rows, data, image in jobs:
        (work / "expected.json").write_bytes(data)
        path = work / "scalar.f3"
        if image is not None:
            path.write_bytes(image)
        else:
            path.unlink(missing_ok=True)
        audit = f3.replay_table(work, isolated, rows, data, target=image is not None)
        item = dict(scope, audit=audit)
        if review is not None:
            item["checks"] = review.check(work, isolated, scope, rows)
        audits.append(item)
    state = "unproved" if review is None else review.overall(audits)
    return dict(format=FORMAT, checker=checker, model=expected, conformance=state, implementations=audits)


def check_interface(root, call):
    """Cold CLI replay, including a correctly pinned but mismatched historical image."""
    import json
    import subprocess

    from examples.history import example
    from tools.benchmark import phase

    native.copy_inputs(root, EXTRA)

    def compare(folder, *, stale=False):
        folder.mkdir(mode=0o700)
        a, b = example(folder, stale=stale)
        return call("diff", folder / "before.json", folder / "after.json", "--objects", folder / "objects",
                    "--expect-before", a, "--expect-after", b, "--check-implication")

    with phase("i5.history", revisions=2, targets=2):
        data = compare(root / "history")
        report = json.loads(data)
        h = report["history"]
        require(canonical(report) == data and report["diagnostic_only"] is True and "disposition" not in report
                and h["conformance"] == "unproved" and h["model"] == model() and trust.identity(h["checker"])
                and report["implication"] == "proved" and [r["relation"] for r in report["entries"]] ==
                ["stronger", "stronger"], "wrong historical comparison")
        require([(r["side"], r["target"], r["profile"], "target" in r["audit"]) for r in h["implementations"]] ==
                [(side, target, profile, image) for side in ("before", "after")
                 for target, profile, image in (("source", a5.PROFILE, False), ("stack", f3.PROFILE, True))],
                "partial historical replay")
        try:
            compare(root / "stale", stale=True)
        except subprocess.CalledProcessError as exc:
            error = json.loads(exc.output)
            require(exc.returncode == 2 and error["reason"] == "INVALID_INPUT_OR_EVIDENCE"
                    and set(error) == {"format", "operation", "reason"}, "incorrect historical rejection")
        else:
            raise ValueError("stale image passed historical replay")
    print("I5 authenticated both revisions on source and stack and rejected a pinned stale image.", flush=True)
