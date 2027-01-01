"""X5. Separate the prefix of genuine fields from the first terminal event."""

from hashlib import sha256
import json

from tools import field_sequence as scan, native, replay, spec_mutations
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "spec.scan"
TOTAL = scan.COUNTS["cases"]


def variants(source):
    reset, ignore = scan.controls(source)
    controls = dict(original=source, reset=reset, ignore=ignore)
    site = b"    Report { fields, end }"
    for name, code in (("clear", source), ("both", reset)):
        require(code.count(site) == 1, "review sequence return site")
        controls[name] = code.replace(site, b"    if end.is_err() { fields.clear(); }\n" + site)
    require(len(set(controls.values())) == 5, "duplicate scanner intervention")
    return controls


def read(raw):
    require(type(raw) is bytes and len(raw) <= native.MAX_PACKET, "bad scan transcript")
    pos = 0
    records = []
    for _ in range(TOTAL):
        start = pos
        while pos < len(raw) and raw[pos] == 3:
            pos += 8
        require(pos + 6 <= len(raw) and raw[pos] in (0, 1, 2, 4)
                and (raw[pos] != 4 or raw[pos + 1] == 0), "invalid scan event")
        records.append((raw[start:pos], raw[pos:pos+6]))
        pos += 6
    require(pos == len(raw), "trailing scan events")
    return records


def clear_errors(raw):
    return b"".join((fields if end[0] == 4 else b"") + end for fields, end in read(raw))


def compare(want, got):
    def trial(rule):
        return spec_mutations.trial(enumerate(want), got.__getitem__, rule, total=TOTAL)

    exact = trial(lambda a, b: a == b)
    prefix = trial(lambda a, b: a[0] == b[0])
    terminal = trial(lambda a, b: a[1] == b[1])
    restored = trial(lambda a, b: a[0] == b[0] and a[1] == b[1])
    require(exact == restored, "restoring scan clauses changed the result")
    return dict(exact=exact, fields_only=prefix, terminal_only=terminal, restored=restored)


def prepare(scope, data, controls, outputs):
    require(tuple(controls) == tuple(outputs) == ("original", "reset", "ignore", "clear", "both"),
            "missing scanner intervention")
    require(sha256(data).hexdigest() == scope["corpus"]
            and sha256(outputs["original"]).hexdigest() == scope["expected"], "detached scan transcript")
    require(outputs["clear"] == clear_errors(outputs["original"])
            and outputs["both"] == clear_errors(outputs["reset"]), "changed clearing intervention")
    records = {name: read(raw) for name, raw in outputs.items()}
    encoded = {name: [(fields.hex(), end.hex()) for fields, end in pairs] for name, pairs in records.items()}
    results = {name: compare(encoded["original"], cases) for name, cases in encoded.items()}
    for name, counts in (("original", (0, 0, 0)), ("reset", (2062, 0, 2062)),
                         ("ignore", (1180, 20, 1180)), ("clear", (2062, 2062, 0)),
                         ("both", (2062, 2062, 2062))):
        require(tuple(results[name][key]["failures"] for key in
                      ("exact", "fields_only", "terminal_only")) == counts, "changed scan sensitivity")
    expected = bytearray()
    for good, cleared, reset, both in zip(records["original"], records["clear"],
                                           records["reset"], records["both"], strict=True):
        changed = good != cleared
        require(changed == (good != reset) and both == (cleared[0], reset[1]),
                "inconsistent scanner failure sets")
        expected.extend((changed, good != reset))
    sources = {path: (native.ROOT / path).read_bytes() for path in
               ("tools/scan_adequacy.py", "lean/ScanAdequacy.lean", "tools/spec_mutations.py")}
    sources.update(scope=canonical(scope), data=data, expected=bytes(expected))
    for name, code in controls.items():
        sources[name + ".rs"] = code
        sources[name + ".bin"] = outputs[name]
    return bytes(expected), dict(subject=replay.identity(sources), scanner=scope["subject"], results=results)


def exercise(source, scope, data, original, compared, check, work, stage, execute):
    with phase(PHASE) as details:
        reset, ignore = compared
        controls = variants(source)
        outputs = dict(original=original, reset=reset, ignore=ignore)
        for name, raw in (("clear", original), ("both", reset)):
            outputs[name] = check(controls[name], clear_errors(raw))
        expected, report = prepare(scope, data, controls, outputs)
        details.update(report)
        proof = stage("ScanAdequacy")
        actual = execute(proof, cwd=work, limit=len(expected))
        require(actual == expected and (work / "sequences.bin").read_bytes() == data
                and (work / proof).read_bytes() == (native.ROOT / "lean" / proof).read_bytes(),
                "changed scan adequacy replay")
        print("Scan guarantees " + json.dumps(report["results"], sort_keys=True), flush=True)


def validate(observed):
    files, _, subject = scan.subject_inputs(native.ROOT)
    data, original, reset, ignore = scan.corpus()
    scope = dict(subject=subject, corpus=sha256(data).hexdigest(),
                 expected=sha256(original).hexdigest(), **scan.COUNTS)
    require(all(observed.get(name) == scope for name in scan.PHASES), "unbound scan measurements")
    outputs = dict(original=original, reset=reset, ignore=ignore, clear=clear_errors(original),
                   both=clear_errors(reset))
    details = prepare(scope, data, variants(files["sequence.rs"]), outputs)[-1]
    require(canonical(observed.get(PHASE)) == canonical(details), "stale scan comparison")
