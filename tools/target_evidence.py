"""Diagnose independent observations of the modeled F6 corpus. No target execution."""

import argparse
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import f6, native, replay, storage, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402

FORMAT = "linura-verify.f6-observation/v1"
CAMPAIGN_FORMAT = "linura-verify.f6-campaign/v1"
LIMIT = 4096
LANES = ("al", "dl", "bl")
SIZE = len(LANES) * f6.PAIRS


def revision_id(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{40}", value) and value != "0" * 40


def plan(revision):
    """Use the F6 owner's complete checker and exact image identities."""
    require(revision_id(revision), "invalid revision identity")
    images = {name: f6.lower(f6.leaf(name)) for name in f6.ENTRIES}
    contract = dict(abi=f6.ABI, entries=f6.ENTRIES, pairs=f6.PAIRS, lanes=LANES)
    return dict(revision=revision, artifact=replay.identity(images),
                workload=replay.identity(f6.checker_inputs(native.ROOT)),
                contract=trust.digest(canonical(contract))), images


def _platform(record):
    # The existing G4 validator also uses revision_id from this module.
    from tools import platform_identity as platform
    return {key: record[key] for key in platform.FIELDS - {"format"}} | {"format": platform.FORMAT}


def _metadata(supplied, *, campaign):
    """The consumer supplies all paths, record pins and collection classifications."""
    path, pin, kind, site, _ = supplied
    require(kind in ("physical", "simulation", "unverified") and trust.identity(site)
            and trust.identity(pin), "invalid collection context")
    record = trust.read_record(path, LIMIT, "F6 observation")
    require(trust.digest(canonical(record)) == pin, "record differs from consumer pin")
    fields = {"format", "run", "target", "runtime", "revision", "artifact", "workload", "contract", "result"}
    digests = fields - {"format", "runtime", "revision"}
    if campaign:
        from tools import platform_identity as platform
        fields.update(platform.FIELDS, {"host"})
        digests.update({"source", "host", "toolchain"})
    require(set(record) == fields and record["format"] == (CAMPAIGN_FORMAT if campaign else FORMAT)
            and revision_id(record["revision"]) and all(trust.identity(record[k]) for k in digests)
            and type(record["runtime"]) is str
            and re.fullmatch(r"[a-zA-Z0-9._+~-]{1,128}", record["runtime"]),
            "invalid F6 campaign observation" if campaign else "invalid F6 observation")
    if campaign:
        require("0" * 64 not in [site, *(record[k] for k in digests)], "empty campaign identity")
        platform.validate(_platform(record))
        if "physical" in (kind, record["kind"]):
            require(not platform.names_simulator(record["runtime"]), "physical runtime names a simulator")
            platform.validate(_platform(record) | {"kind": "physical"})
    return dict(record, pin=pin, reported_kind=kind, site=site)


def _stream(record, stream):
    data = storage.read_regular(Path(stream).absolute(), SIZE, "F6 stream")
    require(len(data) == SIZE and trust.digest(data) == record["result"], "wrong F6 stream")
    return data


def read(supplied):
    record = _metadata(supplied, campaign=False)
    return record, _stream(record, supplied[4])


def read_campaign(supplied):
    """Require a single pin over the shared F6 and G4 observation fields."""
    record = _metadata(supplied, campaign=True)
    return record, _stream(record, supplied[4])


def difference(left, right):
    """The streams have fixed width. Retain one replayable location per comparison."""
    require(len(left) == len(right) == SIZE, "incomplete F6 comparison")
    if left == right:
        return None
    offset = next(i for i, (a, b) in enumerate(zip(left, right)) if a != b)
    pair, lane = divmod(offset, len(LANES))
    entry, operands = divmod(pair, 256 ** 2)
    x, y = divmod(operands, 256)
    return dict(entry=f6.ENTRIES[entry], x=x, y=y, lane=LANES[lane],
                first=left[offset], second=right[offset])


def _source_reference(scope, source, site):
    """Bind the independent collection identifiers to all four shared F6 pins."""
    require(all(trust.identity(key) and key != "0" * 64 for key in (source, site)),
            "invalid campaign source or site")
    return trust.digest(canonical(dict(format="linura-verify.f6-source-reference/v1",
                                       scope=scope, source=source, site=site)))


def source_reference(revision, source, site):
    """Use independently retained identifiers on the reviewed checkout before capture."""
    return _source_reference(plan(revision)[0], source, site)


def _compare(revision, first, repeat, *, campaign, references=None):
    scope, images = plan(revision)
    sides = {"first": first}
    if repeat is not None:
        sides["repeat"] = repeat
    records = {side: _metadata(args, campaign=campaign) for side, args in sides.items()}
    if references is not None:
        for record, pin in zip(records.values(), references, strict=True):
            require(all(record[key] == value for key, value in scope.items())
                    and _source_reference(scope, record["source"], record["site"]) == pin,
                    "campaign source is not bound to current F6 scope")
    gaps, observations = [], {}
    if repeat is not None:
        left, right = records.values()
        for key in ("run", "target", "site", "host", "source") if campaign else ("run", "target", "site"):
            require(left[key] != right[key], "collection identities are not independent")
        if campaign:
            from tools import platform_identity as platform
            require(not Path(first[4]).samefile(repeat[4]), "campaign reuses one stream file")
            comparison = platform.compare(_platform(left), _platform(right))
            # The F6 checks below give more precise revision, classification and byte failures.
            gaps.extend(dict(field=gap["field"]) for gap in comparison["gaps"]
                        if gap["field"] in platform.DESCRIPTION)
    expected = f6.expected_stream(images, changed=False)
    # Validate both sets of metadata and source bindings before opening either stream.
    streams = {side: _stream(record, sides[side][4]) for side, record in records.items()}
    for side, record in records.items():
        data = streams[side]
        observations[side] = record
        for field, value in scope.items():
            if record[field] != value:
                gaps.append(dict(side=side, field=field))
        if campaign and record["reported_kind"] != record["kind"]:
            gaps.append(dict(side=side, field="classification"))
        if record["reported_kind"] != "physical" or (campaign and record["kind"] != "physical"):
            gaps.append(dict(side=side, field="physical_unconfirmed"))
        fault = difference(expected, data)
        if fault is not None:
            gaps.append(dict(side=side, field="oracle", difference=fault))
    if repeat is None:
        gaps.append(dict(field="repeat_unavailable"))
    else:
        if observations["first"]["runtime"] != observations["repeat"]["runtime"]:
            gaps.append(dict(field="runtime"))
        fault = difference(streams["first"], streams["repeat"])
        if fault is not None:
            gaps.append(dict(field="result", difference=fault))
    require(plan(revision)[0] == scope, "F6 comparison scope changed")
    return dict(format=CAMPAIGN_FORMAT if campaign else "linura-verify.f6-comparison/v1",
                scope=scope, observations=observations, match=not gaps, gaps=gaps,
                diagnostic_only=True, qualification="INCONCLUSIVE",
                hardware_authenticated=False, portability_established=False)


def compare(revision, first, repeat=None):
    return _compare(revision, first, repeat, campaign=False)


def compare_campaign(revision, first, repeat):
    """Check independent records and the full F6 oracle, even on equal streams."""
    require(repeat is not None, "missing campaign repeat")
    return _compare(revision, first, repeat, campaign=True)


def compare_bound_campaign(revision, first, repeat, references):
    """Require two separately supplied references. Never downgrade to legacy comparison."""
    require(repeat is not None and type(references) is tuple and len(references) == 2
            and all(trust.identity(pin) and pin != "0" * 64 for pin in references)
            and references[0] != references[1], "invalid campaign source references")
    report = _compare(revision, first, repeat, campaign=True, references=references)
    report.update(format="linura-verify.f6-bound-comparison/v1",
                  source_references=dict(first=references[0], repeat=references[1]))
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("scope").add_argument("revision")
    comparison = sub.add_parser("compare")
    comparison.add_argument("revision")
    comparison.add_argument("first", nargs=5, metavar="INPUT")
    comparison.add_argument("repeat", nargs="*", metavar="REPEAT")
    reference = sub.add_parser("source-reference")
    for field in ("revision", "source", "site"):
        reference.add_argument(field)
    for action in ("campaign", "campaign-bound"):
        campaign = sub.add_parser(action)
        campaign.add_argument("revision")
        if action == "campaign-bound":
            campaign.add_argument("references", nargs=2, metavar="REFERENCE")
        campaign.add_argument("first", nargs=5, metavar="INPUT")
        campaign.add_argument("repeat", nargs=5, metavar="REPEAT")
    args = cli.parse_args(argv)
    try:
        if args.action == "scope":
            report, _ = plan(args.revision)
            status = 0
        elif args.action == "source-reference":
            print(source_reference(args.revision, args.source, args.site))
            return 0
        elif args.action == "campaign-bound":
            report = compare_bound_campaign(args.revision, args.first, args.repeat, tuple(args.references))
            status = 5
        elif args.action == "compare":
            require(len(args.repeat) in (0, 5), "incomplete repeat arguments")
            report = compare(args.revision, args.first, args.repeat or None)
            status = 5
        else:
            report = compare_campaign(args.revision, args.first, args.repeat)
            status = 5
    except (OSError, ValueError, RecursionError):
        cli.exit(2, "Invalid or unavailable F6 comparison inputs.\n")
    sys.stdout.buffer.write(canonical(report))
    return status


if __name__ == "__main__":
    sys.exit(main())
