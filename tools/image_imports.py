"""J14 development checks for the I5 stack profile, outside public v1 admission."""

from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a5, evidence, f3, i5, native, object_decoder, reference_checks, trust
from tools.benchmark import phase
from tools.evidence import canonical, reference
from tools.repository import require


def decode(raw, model):
    require(type(raw) is bytes and 0 < len(raw) <= object_decoder.LIMIT, "invalid mapping length")
    value = object_decoder.mapping_fields(raw)
    require(value.get("profile") == f3.PROFILE, "expected stack profile")
    image = value.get("image")
    require(type(image) is dict and set(image) == {"kind", "revision", "bytes", "sha256"}
            and image["kind"] == "artifact" and type(image["revision"]) is int and image["revision"] == 1
            and trust.identity(image["sha256"]) and type(image["bytes"]) is int
            and 0 < image["bytes"] <= native.MAX_PACKET, "invalid stack reference")
    # Only the shared source inventory goes through J13. Reject extra keys,
    # wrong interpretation, noncanonical input or a missing image before use.
    source = canonical(dict(value, image=None, profile=a5.PROFILE))
    return [image, *object_decoder.decode("mapping", source, model)]


def capture():
    image = f3.HEADER + canonical([["echo", [5, 5], [[1, 0], [12]]]])
    files = {"lib.rs": b"pub fn echo(x: i16) -> i16 { x }\n"}
    with TemporaryDirectory() as tmp:
        store = Path(tmp)
        key = i5.capture(store, files, image=image)
        model = i5.model()
        data = (store / key).read_bytes()
        record = i5.descriptor(store, key, model)
        refs = decode(data, model)
        require(refs == [reference("artifact", image), reference("source", files["lib.rs"])],
                "changed stack imports")
        for ref in refs:
            require(reference(ref["kind"], (store / ref["sha256"]).read_bytes()) == ref, "wrong object")
        return record


def cases(record):
    image = record["image"]
    raw = canonical(record)
    model = record["model"]
    yield "capture", raw, model
    yield "model", raw, "0" * 64
    yield "newline", raw[:-1], model
    yield "whitespace", raw + b" ", model
    yield "duplicate", raw.replace(b'"image":', b'"image":null,"image":'), model
    yield "leading-zero", raw.replace(b'"bytes":', b'"bytes":0', 1), model
    yield "too-long", b"x" * (object_decoder.LIMIT + 1), model
    common = record["sources"]["lib.rs"]
    for name, changes in (
            ("repeated", dict(sources={"a.rs": common, "lib.rs": common})),
            ("absent", dict(image=None)), ("source-only", dict(image=None, profile=a5.PROFILE)),
            ("profile", dict(profile=a5.PROFILE)), ("extra", dict(extra=0)),
            ("missing-root", dict(sources={"a.rs": common})),
            ("source-role", dict(sources={"lib.rs": image})),
            ("path", dict(sources={"lib.rs": common, "../u.rs": common}))):
        yield name, canonical(record | changes), model
    for name, changes in (
            ("min", dict(bytes=1)), ("max", dict(bytes=native.MAX_PACKET)), ("empty", dict(bytes=0)),
            ("excess", dict(bytes=native.MAX_PACKET + 1)), ("bool", dict(bytes=True)),
            ("revision", dict(revision=True)), ("role", dict(kind="source")),
            ("bad-hex", dict(sha256="Z" * 64)), ("digest", dict(sha256="0" * 63)),
            ("unknown", dict(other=None))):
        yield name, canonical(dict(record, image=image | changes)), model


def probes(record):
    for name, raw, model in cases(record):
        try:
            deps = decode(raw, model)
        except ValueError:
            expected = None
        else:
            expected = list(map(reference_checks.literal, deps))
        require((expected is not None) == (name in {"capture", "repeated", "min", "max"}),
                "unexpected image control")
        yield name, dict(raw=raw.decode("latin-1"), model=model), dict(imports=expected)


def exercise(flags, env, work, run_tool):
    with phase("j14.images") as details:
        rows = list(probes(capture()))
        raw = canonical([dict(caseId=i, **data) for i, (_, data, _) in enumerate(rows)])
        require(len(raw) <= evidence.MAX_RECORD, "oversized image corpus")
        (work / "images.json").write_bytes(raw)
        output = run_tool([*flags, "--run", "ImageImportsTests.lean"], env=env, cwd=work, limit=evidence.MAX_RECORD)
        require(output.endswith(b"\n"), "unterminated image output")
        reference_checks.compare_fields(rows, output.splitlines(), stage="J14")
        details.update(cases=len(rows), rejected=sum(result["imports"] is None for _, _, result in rows),
                       profile=f3.PROFILE, max_image=native.MAX_PACKET)
        validate({"j14.images": details})
        print(f"J14 matched {len(rows)} image decodings.", flush=True)
        return len(raw)


def validate(observed):
    expected = dict(cases=25, rejected=21, profile=f3.PROFILE, max_image=native.MAX_PACKET)
    require(canonical(observed.get("j14.images")) == canonical(expected), "incomplete image comparison")
